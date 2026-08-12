#!/usr/bin/env python3
"""
PermiNexus 审计核验引擎（Audit & Verification Engine）
====================================================
核验权限执行结果，构建审计证据包（审批凭证/执行快照/Hash 链），绑定 TraceID。

核心能力：
  1. 审计证据包构建  — 收集审批凭证、执行结果、权限快照 (before/after)
  2. Hash 链绑定      — SHA-256 哈希链防篡改
  3. TraceID 追踪     — 全局 TraceID 串联 感知→判定→审批→执行→审计 全链路
  4. 结果核验         — 执行结果 vs 应有变更比对、审批 DAG 一致性检查
  5. 合规审计报告     — 人类可读审计报告

用法:
  python audit_verifier.py --demo                          # 运行内置 Demo B/C + 防篡改
  python audit_verifier.py --file input.json               # JSON 文件输入
  python audit_verifier.py '<JSON_STRING>'                 # 直接 JSON 输入
"""

import json
import hashlib
import uuid
import sys
import os
import argparse
from datetime import datetime, timezone
from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, field, asdict
from copy import deepcopy

# ============================================================
# 数据模型
# ============================================================

@dataclass
class VerificationCheck:
    """单条核验检查项"""
    check: str          # 检查项名称
    result: str         # "ok" | "warn" | "fail"
    detail: str         # 详细说明


@dataclass
class EvidenceBlock:
    """证据块（含哈希）"""
    data: Dict[str, Any]
    hash_algorithm: str = "sha256"
    hash_value: str = ""
    evidence_type: str = ""  # "approval" | "execution" | "snapshot" | "delta" | "event"

    def compute_hash(self) -> str:
        """计算当前证据块的 SHA-256"""
        canonical = json.dumps(self.data, sort_keys=True, ensure_ascii=False)
        self.hash_value = f"sha256:{hashlib.sha256(canonical.encode()).hexdigest()}"
        return self.hash_value


@dataclass
class AuditPack:
    """审计证据包"""
    trace_id: str
    request_id: str
    generated_at: str
    verification: Dict[str, Any]   # {status, checks}
    evidence: Dict[str, Any]       # {approval, execution, snapshot, delta, chain_root}
    report: str                    # 人类可读审计报告
    tamper_check: Dict[str, Any] = field(default_factory=dict)  # 篡改检测结果


# ============================================================
# 哈希链工具
# ============================================================

class HashChain:
    """
    SHA-256 哈希链 — 防篡改证据链。
    每个证据块的哈希 = SHA-256(前一块哈希 || 当前块 canonical JSON)
    """

    def __init__(self):
        self._chain: List[Tuple[str, EvidenceBlock]] = []  # (block_name, EvidenceBlock)

    def add_block(self, name: str, block: EvidenceBlock) -> str:
        """添加证据块到链上，返回该块的哈希值"""
        canonical = json.dumps(block.data, sort_keys=True, ensure_ascii=False)
        if self._chain:
            prev_hash = self._chain[-1][1].hash_value.split(":", 1)[1]
        else:
            prev_hash = "0000000000000000000000000000000000000000000000000000000000000000"
        chained = (prev_hash + canonical).encode()
        block.hash_value = f"sha256:{hashlib.sha256(chained).hexdigest()}"
        self._chain.append((name, block))
        return block.hash_value

    def chain_root(self) -> str:
        """获取哈希链根"""
        if not self._chain:
            return "sha256:0000000000000000000000000000000000000000000000000000000000000000"
        return self._chain[-1][1].hash_value

    def verify_chain(self) -> Tuple[bool, List[str]]:
        """
        验证整条哈希链完整性。
        返回 (是否完整, [不匹配描述列表])
        """
        mismatches = []
        prev_hash = "0000000000000000000000000000000000000000000000000000000000000000"
        for name, block in self._chain:
            canonical = json.dumps(block.data, sort_keys=True, ensure_ascii=False)
            expected = hashlib.sha256((prev_hash + canonical).encode()).hexdigest()
            actual = block.hash_value.split(":", 1)[1]
            if expected != actual:
                mismatches.append(f"{name}: 预期 {expected[:16]}... 实际 {actual[:16]}...")
            prev_hash = actual
        return len(mismatches) == 0, mismatches

    def to_dict(self) -> Dict[str, Any]:
        """导出链结构"""
        blocks = []
        for name, block in self._chain:
            blocks.append({
                "name": name,
                "type": block.evidence_type,
                "hash": block.hash_value,
            })
        return {
            "blocks": blocks,
            "chain_root": self.chain_root(),
            "block_count": len(blocks),
        }


# ============================================================
# TraceID 生成器
# ============================================================

class TraceIDGenerator:
    """生成全局 TraceID，串联 感知→判定→审批→执行→审计 全链路"""

    PREFIX = "TRACE-PERMINEXUS"

    @staticmethod
    def generate(request_id: str, stage: str = "AUDIT") -> str:
        """
        生成 TraceID。
        格式: TRACE-PERMINEXUS-{short_uuid}
        可通过 request_id 做确定性绑定。
        """
        seed = f"{request_id}|{stage}|{datetime.now(timezone.utc).isoformat()}"
        short = hashlib.sha256(seed.encode()).hexdigest()[:12].upper()
        return f"{TraceIDGenerator.PREFIX}-{short}"

    @staticmethod
    def derive(request_id: str) -> str:
        """从 request_id 确定性派生 TraceID（用于 Demo 一致性）"""
        short = hashlib.sha256(request_id.encode()).hexdigest()[:12].upper()
        return f"{TraceIDGenerator.PREFIX}-{short}"


# ============================================================
# 审计核验引擎
# ============================================================

class AuditVerifier:
    """
    审计核验引擎主类。

    输入：治理任务完整上下文
      - request_id
      - event (事件/意图)
      - risk_result (风险评分)
      - approval_dag (审批 DAG)
      - execution_result (执行结果)
      - permission_snapshot (before/after 快照)
      - expected_delta (应有变更差集)

    输出：
      - AuditPack (审计证据包)
    """

    def __init__(self):
        self.chain = HashChain()
        self.checks: List[VerificationCheck] = []

    # ----------------------------------------------------------
    # 1. 证据块哈希计算
    # ----------------------------------------------------------

    def hash_block(self, data: Dict[str, Any], evidence_type: str) -> EvidenceBlock:
        """创建并哈希一个证据块"""
        block = EvidenceBlock(
            data=deepcopy(data),
            evidence_type=evidence_type
        )
        block.compute_hash()
        return block

    # ----------------------------------------------------------
    # 2. 核验：审批 DAG 一致性
    # ----------------------------------------------------------

    def verify_approval(self, approval_dag: Dict[str, Any]) -> List[VerificationCheck]:
        """核验审批路径是否完整"""
        checks = []

        # 检查是否有审批人
        approvers = []
        for node in approval_dag.get("nodes", []):
            if node.get("approver") and node["approver"] not in ("auto", "系统", "system"):
                approvers.append(node.get("approver_name") or node["approver"])

        if approvers:
            checks.append(VerificationCheck(
                check="审批路径完整性",
                result="ok",
                detail=f"审批链路完整: {' → '.join(approvers)}"
            ))
        elif approval_dag.get("approval_type") == "AUTO":
            checks.append(VerificationCheck(
                check="审批路径完整性",
                result="ok",
                detail="快车道自动审批，无需人工审批人"
            ))
        else:
            checks.append(VerificationCheck(
                check="审批路径完整性",
                result="warn",
                detail="审批路径缺少审批人"
            ))

        # 检查阻断标志
        is_blocked = approval_dag.get("is_blocked", False)
        block_reason = approval_dag.get("block_reason", "")
        if is_blocked:
            checks.append(VerificationCheck(
                check="审批阻断检查",
                result="ok" if block_reason else "warn",
                detail=f"已正确阻断: {block_reason}" if block_reason else "阻断但缺少理由"
            ))

        # 检查 SLA
        sla = approval_dag.get("sla", "")
        if sla and sla != "N/A":
            checks.append(VerificationCheck(
                check="审批 SLA",
                result="ok",
                detail=f"SLA 已设定: {sla}"
            ))

        # 检查确认方式
        confirmation = approval_dag.get("confirmation", "")
        risk_level = approval_dag.get("risk_level", "")
        if risk_level in ("L3", "L4") and not confirmation:
            checks.append(VerificationCheck(
                check="高危确认方式",
                result="warn",
                detail=f"风险等级 {risk_level} 但未要求 TOTP/JIT 确认"
            ))
        elif confirmation:
            checks.append(VerificationCheck(
                check="高危确认方式",
                result="ok",
                detail=f"确认方式: {confirmation}"
            ))

        return checks

    # ----------------------------------------------------------
    # 3. 核验：执行结果 vs 应有变更
    # ----------------------------------------------------------

    def verify_execution(
        self,
        execution_result: Dict[str, Any],
        expected_delta: Dict[str, Any]
    ) -> List[VerificationCheck]:
        """核验执行结果与应有变更（差集）是否一致"""
        checks = []

        # 从执行结果提取实际变更
        actual_changes = execution_result.get("changes", [])
        # 从差集提取应有变更
        expected_changes = expected_delta.get("changes", []) or expected_delta.get("delta", [])

        if not expected_changes:
            # 如果没有差集输入，仅检查执行状态
            status = execution_result.get("status", "")
            if status == "SUCCESS":
                checks.append(VerificationCheck(
                    check="执行状态",
                    result="ok",
                    detail="执行成功完成"
                ))
            elif status == "FAILED":
                error = execution_result.get("error", "未知错误")
                checks.append(VerificationCheck(
                    check="执行状态",
                    result="warn",
                    detail=f"执行失败: {error}"
                ))
            elif status == "PARTIAL_ROLLBACK":
                checks.append(VerificationCheck(
                    check="执行状态",
                    result="warn",
                    detail="部分回滚，存在失败变更"
                ))
            return checks

        # 构建期望与实际集合
        expected_set: Dict[str, set] = {"GRANT": set(), "REVOKE": set()}
        for ch in expected_changes:
            action = ch.get("action", "").upper()
            perm = ch.get("permission", "")
            if action in ("GRANT", "REVOKE"):
                expected_set[action].add(perm)

        actual_set: Dict[str, set] = {"GRANT": set(), "REVOKE": set()}
        for ch in actual_changes:
            action = str(ch.get("action", "")).upper()
            perm = ch.get("permission", "")
            if action in ("GRANT", "REVOKE") and ch.get("result") in ("ok", "SUCCESS", None):
                actual_set[action].add(perm)

        # 比对 GRANT
        missing_grants = expected_set["GRANT"] - actual_set["GRANT"]
        extra_grants = actual_set["GRANT"] - expected_set["GRANT"]
        # 比对 REVOKE
        missing_revokes = expected_set["REVOKE"] - actual_set["REVOKE"]
        extra_revokes = actual_set["REVOKE"] - expected_set["REVOKE"]

        all_match = True
        if missing_grants:
            all_match = False
            checks.append(VerificationCheck(
                check="授权一致性 — 缺失授予",
                result="fail",
                detail=f"应有但未授予的权限: {sorted(missing_grants)}"
            ))
        if extra_grants:
            all_match = False
            checks.append(VerificationCheck(
                check="授权一致性 — 多余授予",
                result="fail",
                detail=f"不应授予但已授予的权限: {sorted(extra_grants)}"
            ))
        if missing_revokes:
            all_match = False
            checks.append(VerificationCheck(
                check="授权一致性 — 缺失回收",
                result="fail",
                detail=f"应回收但未回收的权限: {sorted(missing_revokes)}"
            ))
        if extra_revokes:
            all_match = False
            checks.append(VerificationCheck(
                check="授权一致性 — 多余回收",
                result="fail",
                detail=f"不应回收但已回收的权限: {sorted(extra_revokes)}"
            ))

        if all_match:
            checks.append(VerificationCheck(
                check="授权一致性",
                result="ok",
                detail=f"执行结果与差集完全一致 (授予 {len(actual_set['GRANT'])} 项, 回收 {len(actual_set['REVOKE'])} 项)"
            ))

        # 检查 JIT 过期
        jit = execution_result.get("jit", {})
        if jit.get("enabled"):
            expires_at = jit.get("expires_at", "")
            checks.append(VerificationCheck(
                check="JIT 临时授权",
                result="ok",
                detail=f"JIT 已启用，过期时间: {expires_at}"
            ))

        # 检查 TOTP
        totp_verified = execution_result.get("totp_verified", False)
        if "totp_verified" in execution_result:
            checks.append(VerificationCheck(
                check="TOTP 双重认证",
                result="ok" if totp_verified else "warn",
                detail="TOTP 验证通过" if totp_verified else "TOTP 验证未通过"
            ))

        return checks

    # ----------------------------------------------------------
    # 4. 核验：快照一致性
    # ----------------------------------------------------------

    def verify_snapshot(
        self,
        snapshot: Dict[str, Any],
        execution_result: Dict[str, Any]
    ) -> List[VerificationCheck]:
        """核验 before/after 快照一致性"""
        checks = []

        before = snapshot.get("before", [])
        after = snapshot.get("after", [])
        changes = execution_result.get("changes", [])

        # 从变更推导 after 预期
        expected_after = set(before)
        for ch in changes:
            perm = ch.get("permission", "")
            action = str(ch.get("action", "")).upper()
            if action == "GRANT" and ch.get("result", "fail") in ("ok", "SUCCESS", None):
                expected_after.add(perm)
            elif action == "REVOKE" and ch.get("result", "fail") in ("ok", "SUCCESS", None):
                expected_after.discard(perm)

        actual_after = set(after)
        if expected_after == actual_after:
            checks.append(VerificationCheck(
                check="快照一致性",
                result="ok",
                detail="before→after 快照与变更记录一致"
            ))
        else:
            missing_in_after = expected_after - actual_after
            extra_in_after = actual_after - expected_after
            detail_parts = []
            if missing_in_after:
                detail_parts.append(f"快照缺失: {sorted(missing_in_after)}")
            if extra_in_after:
                detail_parts.append(f"快照多余: {sorted(extra_in_after)}")
            checks.append(VerificationCheck(
                check="快照一致性",
                result="fail",
                detail="; ".join(detail_parts)
            ))

        return checks

    # ----------------------------------------------------------
    # 5. 构建审计证据包
    # ----------------------------------------------------------

    def build_audit_pack(
        self,
        request_id: str,
        event_context: Dict[str, Any],
        risk_result: Dict[str, Any],
        approval_dag: Dict[str, Any],
        execution_result: Dict[str, Any],
        permission_snapshot: Dict[str, Any],
        expected_delta: Optional[Dict[str, Any]] = None,
    ) -> AuditPack:
        """
        构建完整审计证据包。

        参数:
          request_id          — 治理请求 ID
          event_context       — 事件/意图上下文 (来自 event-intent)
          risk_result         — 风险评分结果 (来自 risk-intel)
          approval_dag        — 审批 DAG (来自 approval-orchestrator)
          execution_result    — 执行结果 (来自 execution-agent)
          permission_snapshot — 权限快照 {before, after}
          expected_delta      — 应有变更差集 (来自 identity-twin, 可选)
        """
        self.chain = HashChain()
        self.checks = []
        trace_id = TraceIDGenerator.derive(request_id)

        # --- 构建证据块 ---

        # 事件证据
        event_block = self.hash_block({
            "request_id": request_id,
            "event_type": event_context.get("event_type", ""),
            "target": event_context.get("target", ""),
            "action": event_context.get("action", ""),
            "resource": event_context.get("resource", ""),
            "timestamp": event_context.get("timestamp", ""),
        }, "event")
        self.chain.add_block("event_context", event_block)

        # 风险证据
        risk_block = self.hash_block({
            "request_id": request_id,
            "score": risk_result.get("score", 0),
            "risk_level": risk_result.get("risk_level", ""),
            "risk_label": risk_result.get("risk_label", ""),
            "decision_type": risk_result.get("decision_type", ""),
            "is_blocked": risk_result.get("is_blocked", False),
            "sod_conflicts": risk_result.get("sod_conflicts", []),
            "reasons": risk_result.get("reasons", []),
        }, "risk")
        self.chain.add_block("risk_assessment", risk_block)

        # 审批证据
        approval_block = self.hash_block({
            "request_id": request_id,
            "approval_type": approval_dag.get("approval_type", ""),
            "nodes": approval_dag.get("nodes", []),
            "edges": approval_dag.get("edges", []),
            "sla": approval_dag.get("sla", ""),
            "escalation": approval_dag.get("escalation", ""),
            "confirmation": approval_dag.get("confirmation", ""),
            "is_blocked": approval_dag.get("is_blocked", False),
            "block_reason": approval_dag.get("block_reason", ""),
            "summary": approval_dag.get("summary", ""),
        }, "approval")
        self.chain.add_block("approval_dag", approval_block)

        # 审批核验
        approval_checks = self.verify_approval(approval_dag)
        self.checks.extend(approval_checks)

        # 执行证据
        execution_block = self.hash_block({
            "request_id": request_id,
            "execution_id": execution_result.get("execution_id", ""),
            "status": execution_result.get("status", ""),
            "changes": execution_result.get("changes", []),
            "totp_verified": execution_result.get("totp_verified", False),
            "jit": execution_result.get("jit", {}),
            "rollback_available": execution_result.get("rollback_available", False),
            "error": execution_result.get("error"),
            "timestamp": execution_result.get("timestamp", ""),
        }, "execution")
        self.chain.add_block("execution_result", execution_block)

        # 快照证据
        snapshot_block = self.hash_block({
            "request_id": request_id,
            "before": permission_snapshot.get("before", []),
            "after": permission_snapshot.get("after", []),
        }, "snapshot")
        self.chain.add_block("permission_snapshot", snapshot_block)

        # 快照核验
        snapshot_checks = self.verify_snapshot(permission_snapshot, execution_result)
        self.checks.extend(snapshot_checks)

        # 差集核验（如有）
        if expected_delta:
            delta_block = self.hash_block(expected_delta, "delta")
            self.chain.add_block("expected_delta", delta_block)
            exec_checks = self.verify_execution(execution_result, expected_delta)
            self.checks.extend(exec_checks)
        else:
            # 无差集时仅做执行状态检查
            exec_checks = self.verify_execution(execution_result, {})
            self.checks.extend(exec_checks)

        # --- 汇总核验状态 ---
        results = [c.result for c in self.checks]
        if "fail" in results:
            verification_status = "FAIL"
        elif "warn" in results:
            verification_status = "WARN"
        else:
            verification_status = "PASS"

        # --- 链完整性验证 ---
        chain_valid, chain_mismatches = self.chain.verify_chain()

        # --- 生成审计报告 ---
        report = self._generate_report(
            trace_id, request_id, verification_status,
            event_context, risk_result, approval_dag,
            execution_result, permission_snapshot,
            chain_valid
        )

        # --- 打包 ---
        pack = AuditPack(
            trace_id=trace_id,
            request_id=request_id,
            generated_at=datetime.now(timezone.utc).isoformat(),
            verification={
                "status": verification_status,
                "checks": [asdict(c) for c in self.checks],
            },
            evidence={
                "event": {
                    "data": event_block.data,
                    "hash": event_block.hash_value,
                },
                "risk": {
                    "data": risk_block.data,
                    "hash": risk_block.hash_value,
                },
                "approval": {
                    "data": approval_block.data,
                    "hash": approval_block.hash_value,
                },
                "execution": {
                    "data": execution_block.data,
                    "hash": execution_block.hash_value,
                },
                "snapshot": {
                    "data": snapshot_block.data,
                    "hash": snapshot_block.hash_value,
                },
                "chain": self.chain.to_dict(),
            },
            report=report,
            tamper_check={
                "chain_valid": chain_valid,
                "mismatches": chain_mismatches,
            },
        )

        if expected_delta:
            pack.evidence["delta"] = {
                "data": expected_delta,
                "hash": delta_block.hash_value if hasattr(self, '_delta_block') else "",
            }

        return pack

    # ----------------------------------------------------------
    # 6. 篡改检测
    # ----------------------------------------------------------

    def detect_tamper(self, pack: AuditPack) -> Dict[str, Any]:
        """
        检测审计证据包是否被篡改。
        重新计算每个证据块的哈希并与存储的哈希对比。
        """
        tamper_results = {}
        for key, block_data in pack.evidence.items():
            if key == "chain":
                continue
            if isinstance(block_data, dict) and "data" in block_data and "hash" in block_data:
                stored_hash = block_data["hash"]
                canonical = json.dumps(block_data["data"], sort_keys=True, ensure_ascii=False)
                recomputed = f"sha256:{hashlib.sha256(canonical.encode()).hexdigest()}"
                tamper_results[key] = {
                    "match": stored_hash == recomputed,
                    "stored": stored_hash,
                    "recomputed": recomputed,
                }

        all_match = all(v["match"] for v in tamper_results.values())
        return {
            "tampered": not all_match,
            "results": tamper_results,
            "summary": "所有证据哈希一致，未检测到篡改" if all_match else "检测到哈希不匹配 — 证据可能已被篡改！"
        }

    # ----------------------------------------------------------
    # 7. 生成人类可读审计报告
    # ----------------------------------------------------------

    def _generate_report(
        self,
        trace_id: str,
        request_id: str,
        verification_status: str,
        event_context: Dict[str, Any],
        risk_result: Dict[str, Any],
        approval_dag: Dict[str, Any],
        execution_result: Dict[str, Any],
        snapshot: Dict[str, Any],
        chain_valid: bool,
    ) -> str:
        """生成 Markdown 格式的人类可读审计报告"""

        lines = []
        lines.append("# PermiNexus 审计报告")
        lines.append("")
        lines.append(f"**TraceID**: `{trace_id}`")
        lines.append(f"**Request ID**: `{request_id}`")
        lines.append(f"**生成时间**: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}")
        lines.append(f"**核验结论**: `{verification_status}`")
        lines.append(f"**哈希链完整性**: {'✅ 完整' if chain_valid else '❌ 异常'}")
        lines.append("")

        # === 事件上下文 ===
        lines.append("## 1. 事件上下文（感知）")
        lines.append("")
        event_type = event_context.get("event_type", "未知")
        target = event_context.get("target", "未知")
        action = event_context.get("action", "未知")
        resource = event_context.get("resource", "未知")
        lines.append(f"| 字段 | 值 |")
        lines.append(f"|------|-----|")
        lines.append(f"| 事件类型 | {event_type} |")
        lines.append(f"| 目标主体 | {target} |")
        lines.append(f"| 操作 | {action} |")
        lines.append(f"| 资源 | {resource} |")
        lines.append("")

        # === 风险评估 ===
        lines.append("## 2. 风险评估（判定）")
        lines.append("")
        lines.append(f"| 字段 | 值 |")
        lines.append(f"|------|-----|")
        lines.append(f"| 风险评分 | {risk_result.get('score', 'N/A')}/100 |")
        lines.append(f"| 风险等级 | {risk_result.get('risk_level', 'N/A')} ({risk_result.get('risk_label', '')}) |")
        lines.append(f"| 决策类型 | {risk_result.get('decision_type', 'N/A')} |")
        lines.append(f"| 是否阻断 | {'是' if risk_result.get('is_blocked') else '否'} |")

        sod = risk_result.get("sod_conflicts", [])
        if sod:
            lines.append("")
            lines.append("### SoD 冲突")
            for s in sod:
                lines.append(f"- **{s.get('rule', '')}** — {s.get('name', '')}: {s.get('description', '')}")

        reasons = risk_result.get("reasons", [])
        if reasons:
            lines.append("")
            lines.append("### 风险因子")
            for r in reasons:
                if isinstance(r, dict):
                    lines.append(f"- {r.get('factor', '')}：{r.get('score', '')} 分" + (f" ({r.get('reason', '')})" if r.get('reason') else ""))

        lines.append("")

        # === 审批路径 ===
        lines.append("## 3. 审批路径（审批）")
        lines.append("")
        lines.append(f"| 字段 | 值 |")
        lines.append(f"|------|-----|")
        lines.append(f"| 审批类型 | {approval_dag.get('approval_type', 'N/A')} |")
        lines.append(f"| SLA | {approval_dag.get('sla', 'N/A')} |")
        lines.append(f"| 确认方式 | {approval_dag.get('confirmation', '无')} |")
        lines.append(f"| 升级策略 | {approval_dag.get('escalation', '无')} |")
        lines.append(f"| 是否阻断 | {'是' if approval_dag.get('is_blocked') else '否'} |")

        if approval_dag.get("block_reason"):
            lines.append(f"| 阻断理由 | {approval_dag['block_reason']} |")
        if approval_dag.get("summary"):
            lines.append(f"| 摘要 | {approval_dag['summary']} |")

        nodes = approval_dag.get("nodes", [])
        if nodes:
            lines.append("")
            lines.append("### 审批节点")
            for n in nodes:
                role_badge = ""
                if n.get("confirmation"):
                    role_badge = f" [{n['confirmation']}]"
                lines.append(f"- **{n.get('approver_name', n.get('approver', ''))}** ({n.get('role', '')}){' ✅ 必须' if n.get('required') else ' (可选)'}{role_badge}")

        lines.append("")

        # === 执行结果 ===
        lines.append("## 4. 执行结果（执行）")
        lines.append("")
        exec_status = execution_result.get("status", "N/A")
        status_emoji = {"SUCCESS": "✅", "FAILED": "❌", "PARTIAL_ROLLBACK": "⚠️"}.get(exec_status, "")
        lines.append(f"| 字段 | 值 |")
        lines.append(f"|------|-----|")
        lines.append(f"| 执行状态 | {status_emoji} {exec_status} |")
        lines.append(f"| 执行 ID | {execution_result.get('execution_id', 'N/A')} |")
        lines.append(f"| TOTP 验证 | {'✅ 通过' if execution_result.get('totp_verified') else '未要求/未通过'} |")
        lines.append(f"| 回滚可用 | {'是' if execution_result.get('rollback_available') else '否'} |")

        jit = execution_result.get("jit", {})
        if jit.get("enabled"):
            lines.append(f"| JIT 授权 | 已启用, 过期: {jit.get('expires_at', 'N/A')} |")

        if execution_result.get("error"):
            lines.append(f"| 错误 | {execution_result['error']} |")

        changes = execution_result.get("changes", [])
        if changes:
            lines.append("")
            lines.append("### 变更明细")
            lines.append("")
            lines.append("| # | 操作 | 权限 | 主体 | 结果 | 详情 |")
            lines.append("|---|------|------|------|------|------|")
            for i, ch in enumerate(changes, 1):
                action_map = {"GRANT": "授予", "REVOKE": "回收"}
                action_cn = action_map.get(str(ch.get("action", "")).upper(), ch.get("action", ""))
                result = ch.get("result", "")
                result_emoji = "✅" if result in ("ok", "SUCCESS") else "❌"
                lines.append(f"| {i} | {action_cn} | {ch.get('permission', '')} | {ch.get('subject', '')} | {result_emoji} {result} | {ch.get('detail', '')} |")

        lines.append("")

        # === 权限快照 ===
        lines.append("## 5. 权限快照（核验）")
        lines.append("")
        before = snapshot.get("before", [])
        after = snapshot.get("after", [])
        lines.append(f"**变更前权限**: {', '.join(before) if before else '(空)'}")
        lines.append(f"**变更后权限**: {', '.join(after) if after else '(空)'}")
        lines.append("")

        # === 核验结论 ===
        lines.append("## 6. 核验结论")
        lines.append("")
        lines.append(f"**综合结论**: `{verification_status}`")
        lines.append("")
        for c in self.checks:
            emoji = {"ok": "✅", "warn": "⚠️", "fail": "❌"}.get(c.result, "❓")
            lines.append(f"- {emoji} **{c.check}**: {c.detail}")
        lines.append("")

        # === 哈希链 ===
        lines.append("## 7. 证据哈希链")
        lines.append("")
        chain_info = self.chain.to_dict()
        lines.append(f"**链根哈希**: `{chain_info['chain_root']}`")
        lines.append(f"**证据块数**: {chain_info['block_count']}")
        lines.append(f"**链完整性**: {'✅ 验证通过' if chain_valid else '❌ 哈希链断裂'}")
        lines.append("")
        for b in chain_info["blocks"]:
            lines.append(f"- **{b['name']}** ({b['type']}): `{b['hash']}`")

        lines.append("")
        lines.append("---")
        lines.append(f"*本报告由 PermiNexus Audit Verifier 自动生成，TraceID: `{trace_id}`*")

        return "\n".join(lines)


# ============================================================
# 演示用例
# ============================================================

def get_demo_b_context() -> Dict[str, Any]:
    """Demo B — SoD 阻断场景的完整上下文"""
    return {
        "request_id": "REQ-DEMO-B-001",
        "event_context": {
            "event_type": "PERMISSION_REQUEST",
            "target": "刘工 (EMP-004)",
            "action": "APPROVE_PAYMENT",
            "resource": "财务付款审批权限",
            "timestamp": "2026-08-06T09:00:00Z",
        },
        "risk_result": {
            "score": 95,
            "risk_level": "L4",
            "risk_label": "关键风险",
            "decision_type": "multi_approval",
            "decision_desc": "多方审批 + TOTP + JIT — SoD 冲突需特批",
            "is_blocked": True,
            "sod_conflicts": [
                {
                    "rule": "SOD-01",
                    "name": "供应商银行账户修改 vs 付款操作",
                    "severity": "HARD_BLOCK",
                    "description": "刘工(EMP-004)已持有 MODIFY_SUPPLIER_BANK_ACCOUNT，申请 APPROVE_PAYMENT 触发 SOD-01 硬阻断",
                }
            ],
            "reasons": [
                {"factor": "SoD冲突（硬性禁配）", "score": 50, "reason": "SOD-01: 供应商银行账户修改 vs 付款操作"},
                {"factor": "权限敏感度", "score": 25, "reason": "APPROVE_PAYMENT 为高危财务权限"},
                {"factor": "数据密级", "score": 20, "reason": "L4 高敏感 — 涉及资金流出"},
            ],
        },
        "approval_dag": {
            "request_id": "REQ-DEMO-B-001",
            "risk_level": "L4",
            "risk_label": "关键风险",
            "risk_score": 95,
            "approval_type": "MULTI_APPROVAL_BLOCK",
            "nodes": [
                {
                    "id": "node-1",
                    "approver": "SEC-COMMITTEE",
                    "approver_name": "安全委员会",
                    "role": "SOC",
                    "required": True,
                    "sla_hours": 72,
                    "confirmation": "TOTP",
                },
                {
                    "id": "node-2",
                    "approver": "CISO",
                    "approver_name": "企业 CISO",
                    "role": "CISO",
                    "required": True,
                    "sla_hours": 72,
                    "confirmation": "TOTP + JIT",
                },
            ],
            "edges": [
                {"from_node": "node-1", "to_node": "node-2"},
            ],
            "sla": "72h",
            "escalation": "如果 72h 任一节点超时，升级至 CEO 最终审批",
            "confirmation": "需要 TOTP + JIT",
            "is_blocked": False,
            "block_reason": "",
            "sod_conflicts": [
                {
                    "pair": ["MODIFY_SUPPLIER_BANK_ACCOUNT", "APPROVE_PAYMENT"],
                    "rule": "SOD-01",
                    "severity": "HARD_BLOCK",
                }
            ],
            "summary": "刘工申请 APPROVE_PAYMENT 权限，触发 SOD-01 硬阻断。需安全委员会 + CISO 双重特批，TOTP+JIT 双重确认。",
        },
        "execution_result": {
            "request_id": "REQ-DEMO-B-001",
            "execution_id": "EXEC-DEMO-B-001",
            "status": "SUCCESS",
            "changes": [
                {
                    "permission": "APPROVE_PAYMENT",
                    "action": "GRANT",
                    "subject": "EMP-004",
                    "result": "ok",
                    "detail": "SOD-01 已特批 — 安全委员会 + CISO 审批通过，授予 APPROVE_PAYMENT",
                }
            ],
            "snapshot": {"EMP-004": ["FINANCE_READ", "INVOICE_CREATE", "MODIFY_SUPPLIER_BANK_ACCOUNT"]},
            "jit": {
                "enabled": True,
                "expires_at": "2026-08-13T09:00:00Z",
                "grants": ["APPROVE_PAYMENT"],
            },
            "totp_verified": True,
            "rollback_available": True,
            "rollback_id": "ROLLBACK-DEMO-B-001",
            "timestamp": "2026-08-06T09:01:00Z",
        },
        "permission_snapshot": {
            "before": ["FINANCE_READ", "INVOICE_CREATE", "MODIFY_SUPPLIER_BANK_ACCOUNT"],
            "after": ["FINANCE_READ", "INVOICE_CREATE", "MODIFY_SUPPLIER_BANK_ACCOUNT", "APPROVE_PAYMENT"],
        },
        "expected_delta": {
            "changes": [
                {"permission": "APPROVE_PAYMENT", "action": "GRANT", "reason": "经安全委员会+CISO特批，SOD-01 冲突已处理"},
            ]
        },
    }


def get_demo_c_context() -> Dict[str, Any]:
    """Demo C — 转岗执行场景的完整上下文"""
    return {
        "request_id": "REQ-DEMO-C-001",
        "event_context": {
            "event_type": "TRANSFER",
            "target": "张三 (EMP-001)",
            "action": "转岗: DEV_ROLE → PAY_CORE_ROLE",
            "resource": "RND-A → 支付核心组",
            "timestamp": "2026-08-06T10:00:00Z",
        },
        "risk_result": {
            "score": 75,
            "risk_level": "L3",
            "risk_label": "高风险",
            "decision_type": "parallel",
            "decision_desc": "并行审批 + TOTP + JIT",
            "is_blocked": False,
            "sod_conflicts": [],
            "reasons": [
                {"factor": "转岗跨部门", "score": 30, "reason": "RND→FIN 跨部门转岗"},
                {"factor": "权限敏感度", "score": 25, "reason": "授予 PAY_WRITE/LEDGER_WRITE/PROD_ADMIN 三项高危权限"},
                {"factor": "角色变更幅度", "score": 20, "reason": "研发→支付核心，权限集合完全变更"},
            ],
        },
        "approval_dag": {
            "request_id": "REQ-DEMO-C-001",
            "risk_level": "L3",
            "risk_label": "高风险",
            "risk_score": 75,
            "approval_type": "PARALLEL",
            "nodes": [
                {
                    "id": "node-1",
                    "approver": "EMP-003",
                    "approver_name": "王五",
                    "role": "资源Owner (RND)",
                    "required": True,
                    "sla_hours": 48,
                    "confirmation": "",
                },
                {
                    "id": "node-2",
                    "approver": "EMP-006",
                    "approver_name": "赵六",
                    "role": "安全Owner",
                    "required": True,
                    "sla_hours": 48,
                    "confirmation": "TOTP",
                },
            ],
            "edges": [],
            "sla": "48h",
            "escalation": "如果 48h 超时，升级至安全Owner上级 / SOC",
            "confirmation": "需要 TOTP + JIT",
            "is_blocked": False,
            "block_reason": "",
            "sod_conflicts": [],
            "summary": "张三从研发A组转岗至支付核心组，回收 REPO_READ/CI_READ，授予 PAY_WRITE/LEDGER_WRITE/PROD_ADMIN，7天JIT过渡期。",
        },
        "execution_result": {
            "request_id": "REQ-DEMO-C-001",
            "execution_id": "EXEC-DEMO-C-001",
            "status": "SUCCESS",
            "changes": [
                {"permission": "PAY_WRITE",    "action": "GRANT",  "subject": "EMP-001", "result": "ok", "detail": "授予支付核心权限"},
                {"permission": "LEDGER_WRITE", "action": "GRANT",  "subject": "EMP-001", "result": "ok", "detail": "授予账本写入权限"},
                {"permission": "PROD_ADMIN",   "action": "GRANT",  "subject": "EMP-001", "result": "ok", "detail": "授予生产管理权限"},
                {"permission": "REPO_READ",    "action": "REVOKE", "subject": "EMP-001", "result": "ok", "detail": "回收研发仓库读取权限"},
                {"permission": "CI_READ",      "action": "REVOKE", "subject": "EMP-001", "result": "ok", "detail": "回收 CI 读取权限"},
            ],
            "snapshot": {"EMP-001": ["REPO_READ", "CI_READ"]},
            "jit": {
                "enabled": True,
                "expires_at": "2026-08-13T10:00:00Z",
                "grants": ["PAY_WRITE", "LEDGER_WRITE", "PROD_ADMIN"],
            },
            "totp_verified": True,
            "rollback_available": True,
            "rollback_id": "ROLLBACK-DEMO-C-001",
            "timestamp": "2026-08-06T10:01:00Z",
        },
        "permission_snapshot": {
            "before": ["REPO_READ", "CI_READ"],
            "after": ["PAY_WRITE", "LEDGER_WRITE", "PROD_ADMIN"],
        },
        "expected_delta": {
            "changes": [
                {"permission": "PAY_WRITE",    "action": "GRANT",  "reason": "PAY_CORE_ROLE 基线权限"},
                {"permission": "LEDGER_WRITE", "action": "GRANT",  "reason": "PAY_CORE_ROLE 基线权限"},
                {"permission": "PROD_ADMIN",   "action": "GRANT",  "reason": "PAY_CORE_ROLE 基线权限"},
                {"permission": "REPO_READ",    "action": "REVOKE", "reason": "DEV_ROLE 权限回收"},
                {"permission": "CI_READ",      "action": "REVOKE", "reason": "DEV_ROLE 权限回收"},
            ],
        },
    }


def run_demo() -> bool:
    """运行全部演示用例并返回是否全部通过"""
    verifier = AuditVerifier()
    all_passed = True

    print("=" * 70)
    print("  PermiNexus 审计核验引擎 — 验收演示集")
    print("=" * 70)

    # ============================================================
    # Demo B: SoD 阻断
    # ============================================================
    print("\n" + "=" * 70)
    print("  [Demo B] SoD 冲突阻断 — 审计证据包")
    print("  场景：刘工(EMP-004) 申请 APPROVE_PAYMENT")
    print("  触发 SOD-01 硬阻断 → 安全委员会+CISO 特批 → 授予+JIT")
    print("=" * 70)

    ctx_b = get_demo_b_context()
    pack_b = verifier.build_audit_pack(
        request_id=ctx_b["request_id"],
        event_context=ctx_b["event_context"],
        risk_result=ctx_b["risk_result"],
        approval_dag=ctx_b["approval_dag"],
        execution_result=ctx_b["execution_result"],
        permission_snapshot=ctx_b["permission_snapshot"],
        expected_delta=ctx_b["expected_delta"],
    )

    print(f"\n  TraceID: {pack_b.trace_id}")
    print(f"  核验结论: {pack_b.verification['status']}")
    print(f"  哈希链根: {pack_b.evidence['chain']['chain_root']}")
    print(f"  证据块数: {pack_b.evidence['chain']['block_count']}")
    for c in pack_b.verification["checks"]:
        emoji = {"ok": "✅", "warn": "⚠️", "fail": "❌"}.get(c["result"], "❓")
        print(f"  {emoji} {c['check']}: {c['detail']}")

    # 验收检查
    b_passed = True
    if pack_b.verification['status'] not in ("PASS", "WARN"):
        print(f"  ❌ 核验状态应为 PASS/WARN，实际 {pack_b.verification['status']}")
        b_passed = False
    if pack_b.evidence['chain']['block_count'] < 5:
        print(f"  ❌ 证据块数不足: {pack_b.evidence['chain']['block_count']} < 5")
        b_passed = False
    if not pack_b.tamper_check.get("chain_valid", False) and pack_b.evidence['chain']['block_count'] > 1:
        print(f"  ❌ 哈希链验证失败")
        b_passed = False
    if b_passed:
        print(f"\n  ✅ Demo B 验收通过")
    all_passed = all_passed and b_passed

    # ============================================================
    # Demo C: 转岗执行
    # ============================================================
    print("\n" + "=" * 70)
    print("  [Demo C] 转岗权限回收 — 审计证据包 + 差集核验")
    print("  场景：张三(EMP-001) 从研发A组 → 支付核心组")
    print("  回收 REPO_READ/CI_READ，授予 PAY_WRITE/LEDGER_WRITE/PROD_ADMIN")
    print("=" * 70)

    ctx_c = get_demo_c_context()
    pack_c = verifier.build_audit_pack(
        request_id=ctx_c["request_id"],
        event_context=ctx_c["event_context"],
        risk_result=ctx_c["risk_result"],
        approval_dag=ctx_c["approval_dag"],
        execution_result=ctx_c["execution_result"],
        permission_snapshot=ctx_c["permission_snapshot"],
        expected_delta=ctx_c["expected_delta"],
    )

    print(f"\n  TraceID: {pack_c.trace_id}")
    print(f"  核验结论: {pack_c.verification['status']}")
    print(f"  哈希链根: {pack_c.evidence['chain']['chain_root']}")
    print(f"  证据块数: {pack_c.evidence['chain']['block_count']}")
    for c in pack_c.verification["checks"]:
        emoji = {"ok": "✅", "warn": "⚠️", "fail": "❌"}.get(c["result"], "❓")
        print(f"  {emoji} {c['check']}: {c['detail']}")

    # 验收检查
    c_passed = True
    if pack_c.verification['status'] != "PASS":
        print(f"  ❌ 核验状态应为 PASS，实际 {pack_c.verification['status']}")
        c_passed = False
    # 核对差集一致性
    delta_ok = any(
        c["check"] == "授权一致性" and c["result"] == "ok"
        for c in pack_c.verification["checks"]
    )
    if not delta_ok:
        print(f"  ❌ 执行结果与差集不一致")
        c_passed = False
    if pack_c.evidence['chain']['block_count'] < 6:
        print(f"  ❌ 证据块数不足: {pack_c.evidence['chain']['block_count']} < 6")
        c_passed = False
    if c_passed:
        print(f"\n  ✅ Demo C 验收通过")
    all_passed = all_passed and c_passed

    # ============================================================
    # Demo 3: 防篡改检测
    # ============================================================
    print("\n" + "=" * 70)
    print("  [Demo 3] 防篡改检测")
    print("  场景：篡改审计证据包中的快照数据 → 预期检测到哈希不匹配")
    print("=" * 70)

    # 复制一份 pack_b 并篡改
    tampered_pack_data = deepcopy(asdict(pack_b))
    # 篡改 snapshot 的 after 数据
    tampered_pack_data["evidence"]["snapshot"]["data"]["after"] = [
        "FINANCE_READ", "INVOICE_CREATE", "MODIFY_SUPPLIER_BANK_ACCOUNT", "APPROVE_PAYMENT", "SUPER_ADMIN"
    ]  # 多出了 SUPER_ADMIN

    # 重新检测
    tampered_pack = AuditPack(**tampered_pack_data)
    tamper_result = verifier.detect_tamper(tampered_pack)

    print(f"\n  📝 原始 after: [{', '.join(pack_b.evidence['snapshot']['data']['after'])}]")
    print(f"  ⚠️  篡改 after: [{', '.join(tampered_pack_data['evidence']['snapshot']['data']['after'])}]")
    print(f"  检测结果: {'✅ 未篡改' if not tamper_result['tampered'] else '❌ 检测到篡改'}")

    for key, r in tamper_result["results"].items():
        status = "✅ 匹配" if r["match"] else "❌ 不匹配"
        print(f"    {key}: {status}")

    t_passed = tamper_result["tampered"] and not tamper_result["results"].get("snapshot", {}).get("match", True)
    if t_passed:
        print(f"\n  ✅ 防篡改演示通过 — 成功检测到快照数据被篡改")
    else:
        print(f"\n  ❌ 防篡改演示失败 — 未检测到篡改或检测结果不正确")
    all_passed = all_passed and t_passed

    # ============================================================
    # 输出审计报告
    # ============================================================
    print("\n" + "=" * 70)
    print("  审计报告示例 (Demo B)")
    print("=" * 70)
    print(pack_b.report)

    print("\n" + "=" * 70)
    print(f"  总体: {'✅ 全部验收通过' if all_passed else '❌ 存在失败用例'}")
    print("=" * 70)

    return all_passed


# ============================================================
# CLI 入口
# ============================================================

def parse_args():
    parser = argparse.ArgumentParser(
        description="PermiNexus 审计核验引擎 — Audit & Verification Engine"
    )
    parser.add_argument(
        "input", nargs="?",
        help="JSON 输入字符串（治理任务完整上下文）"
    )
    parser.add_argument(
        "--file", "-f",
        help="JSON 输入文件路径"
    )
    parser.add_argument(
        "--demo", action="store_true",
        help="运行内置演示用例 (Demo B / Demo C / 防篡改)"
    )
    parser.add_argument(
        "--output", "-o",
        help="输出审计证据包到指定 JSON 文件"
    )
    parser.add_argument(
        "--report", "-r",
        help="输出审计报告到指定 Markdown 文件"
    )
    return parser.parse_args()


def main():
    args = parse_args()

    if args.demo:
        success = run_demo()
        sys.exit(0 if success else 1)

    # 从文件或命令行加载输入
    input_data = None
    if args.file:
        with open(args.file, "r", encoding="utf-8") as f:
            input_data = json.load(f)
    elif args.input:
        input_data = json.loads(args.input)
    else:
        print("用法: python audit_verifier.py --demo | --file input.json | '<JSON>'")
        sys.exit(1)

    verifier = AuditVerifier()
    pack = verifier.build_audit_pack(
        request_id=input_data["request_id"],
        event_context=input_data.get("event_context", {}),
        risk_result=input_data.get("risk_result", {}),
        approval_dag=input_data.get("approval_dag", {}),
        execution_result=input_data.get("execution_result", {}),
        permission_snapshot=input_data.get("permission_snapshot", {}),
        expected_delta=input_data.get("expected_delta"),
    )

    result = asdict(pack)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        print(f"✅ 审计证据包已保存至: {args.output}")

    if args.report:
        with open(args.report, "w", encoding="utf-8") as f:
            f.write(pack.report)
        print(f"✅ 审计报告已保存至: {args.report}")

    if not args.output and not args.report:
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
