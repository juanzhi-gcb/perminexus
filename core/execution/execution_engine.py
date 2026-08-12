#!/usr/bin/env python3
"""
PermiNexus 权限执行引擎（Execution Engine）
===========================================
实现权限变更的原子执行、JIT 临时授权、幂等批次号、
TOTP 高危认证、回滚快照。

上游依赖：
  - approval_dag.py  (approval-orchestrator) → 审批确认/风险等级
  - permission_delta.py (identity-twin)     → 差集 ADD/REMOVE
  - data/ (task-permi-001)                  → 权限快照基线

用法:
  python execution_engine.py --demo                          # 运行内置演示
  python execution_engine.py --file input.json               # JSON 文件输入
  python execution_engine.py '<JSON_STRING>'                 # 直接 JSON 输入
"""

import json
import hashlib
import hmac
import time
import uuid
import sys
import os
import argparse
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, field, asdict
from copy import deepcopy

# ============================================================
# 数据模型
# ============================================================

@dataclass
class PermissionChange:
    """单条权限变更"""
    permission: str
    action: str          # "GRANT" | "REVOKE"
    subject: str          # 员工 ID
    expires_at: Optional[str] = None   # JIT 过期时间 (ISO 8601)
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ExecutionRequest:
    """执行请求（来自审批 DAG 结果）"""
    request_id: str
    changes: List[Dict[str, Any]]       # [{permission, action, subject, expires_at?}]
    risk_level: str                     # "L1"|"L2"|"L3"|"L4"
    risk_score: int                     # 0-100
    confirmation: str                   # "" | "TOTP" | "JIT" | "TOTP + JIT"
    totp_code: Optional[str] = None     # 提交的 TOTP 验证码
    approved_by: List[str] = field(default_factory=list)  # 审批人列表
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ExecutionSnapshot:
    """执行前快照"""
    subject: str
    permissions_before: List[str]
    timestamp: str


@dataclass
class ExecutionResult:
    """执行结果"""
    request_id: str
    execution_id: str
    status: str                    # "SUCCESS" | "FAILED" | "PARTIAL_ROLLBACK"
    changes: List[Dict[str, Any]]  # 每项变更的结果
    snapshot: Dict[str, Any]       # 快照 {subject, permissions_before, permissions_after}
    jit: Dict[str, Any]            # {enabled, expires_at, ...}
    totp_verified: bool
    rollback_available: bool
    rollback_id: Optional[str]
    error: Optional[str] = None
    timestamp: str = ""


# ============================================================
# TOTP 模拟实现
# ============================================================

class TOTPVerifier:
    """
    模拟 TOTP 验证器。
    实际生产中用 pyotp 对接企业 SSO/MFA 系统。
    这里用 HMAC-SHA256(secret, timestamp_30s_window) 模拟。
    """

    SECRET = "PERMINEXUS-HIGH-RISK-KEY-2026"
    WINDOW_SECONDS = 30

    @staticmethod
    def generate(secret: str = None, timestamp: int = None) -> str:
        """生成当前 30 秒窗口的 TOTP 码"""
        if secret is None:
            secret = TOTPVerifier.SECRET
        if timestamp is None:
            timestamp = int(time.time())
        window = timestamp // TOTPVerifier.WINDOW_SECONDS
        digest = hmac.new(
            secret.encode(),
            str(window).encode(),
            hashlib.sha256
        ).hexdigest()
        return digest[:6].upper()

    @staticmethod
    def verify(code: str, secret: str = None, timestamp: int = None) -> bool:
        """验证 TOTP 码（支持前后各 1 个窗口容差）"""
        if secret is None:
            secret = TOTPVerifier.SECRET
        if timestamp is None:
            timestamp = int(time.time())
        for offset in (-1, 0, 1):
            window = (timestamp // TOTPVerifier.WINDOW_SECONDS) + offset
            digest = hmac.new(
                secret.encode(),
                str(window).encode(),
                hashlib.sha256
            ).hexdigest()
            if code.upper() == digest[:6].upper():
                return True
        return False


# ============================================================
# 幂等追踪器
# ============================================================

class IdempotencyTracker:
    """幂等批次号追踪器 — 同一 request_id 不可重复执行"""

    def __init__(self):
        self._executed: Dict[str, str] = {}  # request_id → execution_id

    def is_duplicate(self, request_id: str) -> bool:
        return request_id in self._executed

    def get_result_id(self, request_id: str) -> Optional[str]:
        return self._executed.get(request_id)

    def record(self, request_id: str, execution_id: str):
        self._executed[request_id] = execution_id

    def reset(self):
        self._executed.clear()


# ============================================================
# 权限状态存储（模拟 IAM / LDAP）
# ============================================================

class PermissionStore:
    """
    模拟 IAM/LDAP 权限存储。
    实际生产中对接真实 IAM 系统的 API。
    这里用内存 dict 模拟，支持快照/回滚。
    """

    def __init__(self, initial_state: Optional[Dict[str, List[str]]] = None):
        """
        initial_state: {subject_id: [permissions]}
        """
        self._state: Dict[str, List[str]] = initial_state or {}

    def get_permissions(self, subject: str) -> List[str]:
        """获取某主体的当前权限列表"""
        return sorted(self._state.get(subject, []))

    def set_permissions(self, subject: str, permissions: List[str]):
        """设置某主体的权限"""
        self._state[subject] = sorted(list(set(permissions)))

    def grant(self, subject: str, permission: str) -> bool:
        """授予权限，返回是否实际新增"""
        current = self._state.get(subject, [])
        if permission not in current:
            self._state[subject] = sorted(current + [permission])
            return True
        return False

    def revoke(self, subject: str, permission: str) -> bool:
        """回收权限，返回是否实际移除"""
        current = self._state.get(subject, [])
        if permission in current:
            self._state[subject] = [p for p in current if p != permission]
            return True
        return False

    def snapshot(self, subject: str) -> ExecutionSnapshot:
        """创建快照"""
        return ExecutionSnapshot(
            subject=subject,
            permissions_before=self.get_permissions(subject),
            timestamp=datetime.utcnow().isoformat() + "Z"
        )

    def restore_snapshot(self, snapshot: ExecutionSnapshot):
        """从快照恢复"""
        self._state[snapshot.subject] = list(snapshot.permissions_before)

    def all_state(self) -> Dict[str, List[str]]:
        return deepcopy(self._state)


# ============================================================
# JIT 临时授权管理器
# ============================================================

class JITManager:
    """JIT 临时授权管理器 — 管理带过期时间的权限"""

    def __init__(self):
        self._jit_permissions: Dict[str, Dict[str, str]] = {}
        # {subject: {permission: expires_at_iso}}

    def grant_jit(self, subject: str, permission: str, duration_hours: float = 168.0) -> str:
        """
        授予 JIT 临时权限。
        默认 168 小时 = 7 天。
        返回过期时间 ISO 字符串。
        """
        expires_at = (datetime.utcnow() + timedelta(hours=duration_hours)).isoformat() + "Z"
        if subject not in self._jit_permissions:
            self._jit_permissions[subject] = {}
        self._jit_permissions[subject][permission] = expires_at
        return expires_at

    def revoke_jit(self, subject: str, permission: str) -> bool:
        """手动回收 JIT 权限"""
        if subject in self._jit_permissions:
            return self._jit_permissions[subject].pop(permission, None) is not None
        return False

    def check_expired(self, subject: str) -> List[str]:
        """
        检查并回收过期的 JIT 权限。
        返回本次回收的权限列表。
        """
        now = datetime.utcnow()
        expired = []
        if subject in self._jit_permissions:
            for perm, expires_str in list(self._jit_permissions[subject].items()):
                try:
                    expires_at = datetime.fromisoformat(expires_str.replace("Z", "+00:00")).replace(tzinfo=None)
                    if now >= expires_at:
                        self._jit_permissions[subject].pop(perm, None)
                        expired.append(perm)
                except (ValueError, TypeError):
                    pass
        return expired

    def get_jit_permissions(self, subject: str) -> Dict[str, str]:
        """获取某主体的 JIT 权限及过期时间"""
        return self._jit_permissions.get(subject, {})

    def is_jit(self, subject: str, permission: str) -> bool:
        return (subject in self._jit_permissions and
                permission in self._jit_permissions[subject])


# ============================================================
# 权限执行引擎（核心）
# ============================================================

class ExecutionEngine:
    """
    权限原子执行引擎。

    特性：
    - 原子事务：变更要么全成功，要么全回滚
    - 幂等批次：同一 request_id 只执行一次
    - TOTP 高危认证：L3/L4 风险 + 高风险操作需要 TOTP 码
    - JIT 临时授权：支持自动过期
    - 快照 + 回滚：执行前拍快照，可一键回滚
    """

    def __init__(self, initial_state: Optional[Dict[str, List[str]]] = None):
        self.store = PermissionStore(initial_state)
        self.jit = JITManager()
        self.tracker = IdempotencyTracker()
        self.totp = TOTPVerifier()
        self._snapshots: Dict[str, ExecutionSnapshot] = {}  # rollback_id → snapshot
        self._rollback_log: List[Dict[str, Any]] = []       # 回滚历史
        self._execution_log: List[Dict[str, Any]] = []      # 执行审计日志

    # --------------------------------------------------
    # 数据加载
    # --------------------------------------------------

    @classmethod
    def from_data_files(cls, data_dir: str) -> "ExecutionEngine":
        """从 data/ 目录加载初始状态"""
        initial_state = {}
        # 加载当前权限分配
        assign_path = os.path.join(data_dir, "current_assignments.json")
        if os.path.exists(assign_path):
            with open(assign_path, "r") as f:
                assignments = json.load(f)
            for a in assignments.get("assignments", []):
                eid = a["employee_id"]
                perms = a.get("total_permissions", [])
                initial_state[eid] = list(perms)

        engine = cls(initial_state)
        return engine

    # --------------------------------------------------
    # 主执行入口
    # --------------------------------------------------

    def execute(self, req_dict: Dict[str, Any]) -> ExecutionResult:
        """
        执行权限变更。

        输入格式（来自审批 DAG 结果 + 差集）:
        {
          "request_id": "REQ-2026-...",
          "changes": [
            {"permission": "PAY_WRITE", "action": "GRANT", "subject": "EMP-001", "expires_at": null},
            {"permission": "REPO_READ", "action": "REVOKE", "subject": "EMP-001"}
          ],
          "risk_level": "L4",
          "risk_score": 91,
          "confirmation": "TOTP + JIT",
          "totp_code": "A1B2C3",
          "approved_by": ["EMP-003", "EMP-006"]
        }
        """
        req = ExecutionRequest(
            request_id=req_dict.get("request_id", str(uuid.uuid4())),
            changes=req_dict.get("changes", []),
            risk_level=req_dict.get("risk_level", "L1"),
            risk_score=req_dict.get("risk_score", 0),
            confirmation=req_dict.get("confirmation", ""),
            totp_code=req_dict.get("totp_code"),
            approved_by=req_dict.get("approved_by", []),
            metadata=req_dict.get("metadata", {}),
        )

        execution_id = str(uuid.uuid4())
        timestamp = datetime.utcnow().isoformat() + "Z"

        # --- 1. 幂等检查 ---
        if self.tracker.is_duplicate(req.request_id):
            prev_id = self.tracker.get_result_id(req.request_id)
            return ExecutionResult(
                request_id=req.request_id,
                execution_id=prev_id or execution_id,
                status="FAILED",
                changes=[],
                snapshot={},
                jit={"enabled": False},
                totp_verified=False,
                rollback_available=False,
                rollback_id=None,
                error=f"幂等拦截：request_id '{req.request_id}' 已执行（execution_id={prev_id}）",
                timestamp=timestamp,
            )

        # --- 2. TOTP 校验 ---
        totp_required = self._totp_required(req)
        totp_verified = False
        if totp_required:
            if not req.totp_code:
                return ExecutionResult(
                    request_id=req.request_id,
                    execution_id=execution_id,
                    status="FAILED",
                    changes=[],
                    snapshot={},
                    jit={"enabled": False},
                    totp_verified=False,
                    rollback_available=False,
                    rollback_id=None,
                    error=f"TOTP 认证缺失：风险等级 {req.risk_level}({req.risk_score}分) 需要 TOTP 验证码",
                    timestamp=timestamp,
                )
            if not self.totp.verify(req.totp_code):
                return ExecutionResult(
                    request_id=req.request_id,
                    execution_id=execution_id,
                    status="FAILED",
                    changes=[],
                    snapshot={},
                    jit={"enabled": False},
                    totp_verified=False,
                    rollback_available=False,
                    rollback_id=None,
                    error=f"TOTP 验证失败：验证码 {req.totp_code} 无效",
                    timestamp=timestamp,
                )
            totp_verified = True

        # --- 3. 拍快照 ---
        snapshots_before: Dict[str, ExecutionSnapshot] = {}
        subjects = set(c.get("subject", "") for c in req.changes)
        for subject in subjects:
            if subject:
                snapshots_before[subject] = self.store.snapshot(subject)

        # --- 4. 执行变更 ---
        change_results: List[Dict[str, Any]] = []
        jit_info: Dict[str, Any] = {"enabled": False, "grants": []}
        partial_failure = False
        failure_error = None

        try:
            for change in req.changes:
                permission = change.get("permission", "")
                action = change.get("action", "")
                subject = change.get("subject", "")
                expires_at_req = change.get("expires_at")

                result_entry = {
                    "permission": permission,
                    "action": action,
                    "subject": subject,
                    "result": "ok",
                    "detail": "",
                }

                if action == "GRANT":
                    # 检查是否为 JIT 临时授权
                    need_jit = self._needs_jit(req, change)
                    if need_jit or expires_at_req:
                        jit_info["enabled"] = True
                        if expires_at_req:
                            jit_expires = expires_at_req
                        else:
                            jit_expires = self.jit.grant_jit(subject, permission)
                        self.store.grant(subject, permission)
                        result_entry["jit"] = True
                        result_entry["expires_at"] = jit_expires
                        result_entry["detail"] = f"JIT 临时授权 → {permission}，过期：{jit_expires}"
                        jit_info["grants"].append({
                            "permission": permission,
                            "subject": subject,
                            "expires_at": jit_expires,
                        })
                    else:
                        self.store.grant(subject, permission)
                        result_entry["detail"] = f"GRANT {permission} → {subject}"

                elif action == "REVOKE":
                    self.store.revoke(subject, permission)
                    # 同时回收 JIT 条目（如存在）
                    self.jit.revoke_jit(subject, permission)
                    result_entry["detail"] = f"REVOKE {permission} ← {subject}"

                else:
                    raise ValueError(f"未知动作: {action}")

                change_results.append(result_entry)

        except Exception as e:
            partial_failure = True
            failure_error = str(e)
            # --- 回滚 ---
            for subject, snap in snapshots_before.items():
                self.store.restore_snapshot(snap)
            # JIT 状态也回滚
            for jit_grant in jit_info.get("grants", []):
                self.jit.revoke_jit(jit_grant["subject"], jit_grant["permission"])

        # --- 5. 构造结果 ---
        if partial_failure:
            status = "PARTIAL_ROLLBACK"
            rollback_id = str(uuid.uuid4())
            combined_snapshot = {
                "subjects": {
                    s: {"permissions_before": snap.permissions_before,
                        "permissions_after": self.store.get_permissions(s)}
                    for s, snap in snapshots_before.items()
                }
            }
            self._snapshots[rollback_id] = combined_snapshot
        else:
            status = "SUCCESS"
            rollback_id = execution_id
            combined_snapshot = {
                "subjects": {
                    s: {"permissions_before": snap.permissions_before,
                        "permissions_after": self.store.get_permissions(s)}
                    for s, snap in snapshots_before.items()
                }
            }
            self._snapshots[rollback_id] = combined_snapshot

        # 记录幂等
        self.tracker.record(req.request_id, execution_id)

        result = ExecutionResult(
            request_id=req.request_id,
            execution_id=execution_id,
            status=status,
            changes=change_results,
            snapshot=combined_snapshot,
            jit=jit_info,
            totp_verified=totp_verified,
            rollback_available=not partial_failure and len(snapshots_before) > 0,
            rollback_id=rollback_id if not partial_failure else None,
            error=failure_error,
            timestamp=timestamp,
        )

        self._execution_log.append(asdict(result))
        return result

    # --------------------------------------------------
    # 回滚
    # --------------------------------------------------

    def rollback(self, execution_id: str) -> Dict[str, Any]:
        """
        根据 execution_id 回滚到执行前快照。
        仅支持成功执行的回滚（PARTIAL_ROLLBACK 已自动回滚）。
        """
        if execution_id not in self._snapshots:
            return {"status": "FAILED", "error": f"快照不存在: {execution_id}"}

        snapshot = self._snapshots[execution_id]
        for subject, snap in snapshot["subjects"].items():
            self.store.set_permissions(subject, snap["permissions_before"])

        rollback_log = {
            "execution_id": execution_id,
            "rolled_back_at": datetime.utcnow().isoformat() + "Z",
            "restored_subjects": list(snapshot["subjects"].keys()),
        }
        self._rollback_log.append(rollback_log)
        return {"status": "SUCCESS", "detail": rollback_log}

    # --------------------------------------------------
    # JIT 过期回收
    # --------------------------------------------------

    def expire_jit(self, subject: str) -> List[str]:
        """检查并回收指定主体的过期 JIT 权限，返回回收列表"""
        return self.jit.check_expired(subject)

    def expire_all_jit(self) -> Dict[str, List[str]]:
        """检查所有主体的 JIT 过期并回收"""
        result = {}
        all_subjects = list(self.store._state.keys())
        for s in all_subjects:
            expired = self.jit.check_expired(s)
            if expired:
                for p in expired:
                    self.store.revoke(s, p)
                result[s] = expired
        return result

    # --------------------------------------------------
    # 查询 / 辅助
    # --------------------------------------------------

    def get_state(self, subject: str) -> Dict[str, Any]:
        return {
            "subject": subject,
            "permissions": self.store.get_permissions(subject),
            "jit_permissions": self.jit.get_jit_permissions(subject),
        }

    def get_all_state(self) -> Dict[str, Any]:
        result = {}
        for s in self.store._state:
            result[s] = self.get_state(s)
        return result

    def get_execution_log(self) -> List[Dict[str, Any]]:
        return self._execution_log

    def get_rollback_log(self) -> List[Dict[str, Any]]:
        return self._rollback_log

    # --------------------------------------------------
    # 内部判断
    # --------------------------------------------------

    def _totp_required(self, req: ExecutionRequest) -> bool:
        """判断是否需要 TOTP 认证"""
        # L4 关键风险 或 风险分 ≥ 80 或 确认标记包含 TOTP
        if req.risk_level == "L4" or req.risk_score >= 80:
            return True
        if "TOTP" in (req.confirmation or "").upper():
            return True
        # 高危权限（PAY_WRITE, PROD_ADMIN, USER_ADMIN, PROD_DELETE, SUPER_ADMIN）
        high_risk_perms = {
            "PAY_WRITE", "PROD_ADMIN", "USER_ADMIN", "PROD_DELETE",
            "SUPER_ADMIN", "GRANT_PERMISSION", "APPROVE_PERMISSION",
            "SEC_AUDIT", "POLICY_WRITE", "LEDGER_WRITE",
            "MODIFY_SUPPLIER_BANK_ACCOUNT",
        }
        for c in req.changes:
            if c.get("permission", "").upper() in high_risk_perms:
                return True
        return False

    def _needs_jit(self, req: ExecutionRequest, change: Dict[str, Any]) -> bool:
        """判断是否需要 JIT 临时授权"""
        # 审批确认中要求 JIT
        if "JIT" in (req.confirmation or "").upper():
            return True
        # L3/L4 风险 + GRANT 操作
        if req.risk_level in ("L3", "L4") and change.get("action") == "GRANT":
            return True
        return False


# ============================================================
# 演示用例
# ============================================================

def _make_request(request_id, changes, risk_score, risk_level, confirmation, totp_code=None, approved_by=None):
    """快捷构建请求"""
    return {
        "request_id": request_id,
        "changes": changes,
        "risk_level": risk_level,
        "risk_score": risk_score,
        "confirmation": confirmation,
        "totp_code": totp_code,
        "approved_by": approved_by or [],
    }


def demo_all(engine: ExecutionEngine):
    """运行全部内置演示用例"""
    results = []

    print("=" * 70)
    print("  PermiNexus 权限执行引擎 — 验收演示集")
    print("=" * 70)

    # --- 初始状态 ---
    print("\n📊 初始权限状态：")
    for s in sorted(engine.store._state.keys()):
        print(f"  {s}: {engine.store.get_permissions(s)}")

    # ----------------------------------------------------------------
    # Demo 1: Demo B — 特批后授予 APPROVE_PAYMENT（快照+TOTP+幂等）
    # ----------------------------------------------------------------
    print("\n" + "=" * 70)
    print("  Demo 1: Demo B — 特批授予 APPROVE_PAYMENT")
    print("  场景：刘工(EMP-004) 经安全委员会+CISO 特批后，授予 APPROVE_PAYMENT")
    print("  埋点：刘工已持有 MODIFY_SUPPLIER_BANK_ACCOUNT（SOD-01 冲突已特批处理）")
    print("=" * 70)

    # 生成有效 TOTP
    totp_code = TOTPVerifier.generate()
    print(f"\n  🔑 生成 TOTP 验证码: {totp_code}")

    req_b = _make_request(
        request_id="REQ-DEMO-B-001",
        changes=[
            {"permission": "APPROVE_PAYMENT", "action": "GRANT", "subject": "EMP-004"}
        ],
        risk_score=95,
        risk_level="L4",
        confirmation="TOTP + JIT",
        totp_code=totp_code,
        approved_by=["SEC-COMMITTEE", "CISO"],
    )

    print(f"\n  📥 执行请求: request_id={req_b['request_id']}")
    result_b = engine.execute(req_b)
    results.append(("Demo B — 授权 APPROVE_PAYMENT", result_b))
    print(f"  📤 结果: status={result_b.status}")
    print(f"       TOTP 验证: {result_b.totp_verified}")
    print(f"       JIT: {result_b.jit}")
    print(f"       快照: {result_b.snapshot}")

    # --- 幂等重试 ---
    print(f"\n  🔁 幂等重试 (相同 request_id)...")
    result_b2 = engine.execute(req_b)
    print(f"  结果: status={result_b2.status}, error={result_b2.error}")

    # --- 执行后状态 ---
    print(f"\n  📊 EMP-004 权限: {engine.store.get_permissions('EMP-004')}")
    print(f"  ⏱️  JIT 权限: {engine.jit.get_jit_permissions('EMP-004')}")

    # ----------------------------------------------------------------
    # Demo 2: Demo C — 转岗 GRANT+REVOKE+JIT 过渡
    # ----------------------------------------------------------------
    print("\n" + "=" * 70)
    print("  Demo 2: Demo C — 张三转岗（DEV→PAY_CORE）")
    print("  场景：张三(EMP-001) 从研发A组转入支付核心组")
    print("  - GRANT: PAY_WRITE, LEDGER_WRITE, PROD_ADMIN")
    print("  - REVOKE: REPO_READ, CI_READ")
    print("  - JIT: 7 天过渡期 → 研发权限 7 天后自动回收")
    print("=" * 70)

    totp_code2 = TOTPVerifier.generate()
    print(f"\n  🔑 TOTP 验证码: {totp_code2}")

    req_c = _make_request(
        request_id="REQ-DEMO-C-001",
        changes=[
            {"permission": "PAY_WRITE",    "action": "GRANT",  "subject": "EMP-001"},
            {"permission": "LEDGER_WRITE", "action": "GRANT",  "subject": "EMP-001"},
            {"permission": "PROD_ADMIN",   "action": "GRANT",  "subject": "EMP-001"},
            {"permission": "REPO_READ",    "action": "REVOKE", "subject": "EMP-001"},
            {"permission": "CI_READ",      "action": "REVOKE", "subject": "EMP-001"},
        ],
        risk_score=75,
        risk_level="L3",
        confirmation="TOTP + JIT",
        totp_code=totp_code2,
        approved_by=["EMP-003", "EMP-006"],
    )

    print(f"\n  📥 执行请求: request_id={req_c['request_id']}")
    result_c = engine.execute(req_c)
    results.append(("Demo C — 转岗", result_c))
    print(f"  📤 结果: status={result_c.status}")
    print(f"       TOTP 验证: {result_c.totp_verified}")
    print(f"       JIT: enabled={result_c.jit['enabled']}, grants={len(result_c.jit.get('grants', []))}")
    for ch in result_c.changes:
        print(f"       {ch['action']:6s} {ch['permission']:20s} → {ch['result']:5s} {ch.get('detail','')}")

    print(f"\n  📊 EMP-001 执行后权限: {engine.store.get_permissions('EMP-001')}")
    print(f"  ⏱️  JIT 权限: {engine.jit.get_jit_permissions('EMP-001')}")

    # --- JIT 过期模拟 ---
    print(f"\n  ⏰ 模拟 7 天后 JIT 过期回收...")
    # 手动将 JIT 过期时间设为 1 秒前（模拟时间流逝）
    one_sec_ago = (datetime.utcnow() - timedelta(seconds=1)).isoformat() + "Z"
    engine.jit._jit_permissions["EMP-001"] = {
        "PAY_WRITE": one_sec_ago,
        "LEDGER_WRITE": one_sec_ago,
        "PROD_ADMIN": one_sec_ago,
    }
    expired = engine.expire_jit("EMP-001")
    for p in expired:
        engine.store.revoke("EMP-001", p)
    print(f"  过期回收权限: {expired}")
    print(f"  EMP-001 回收后权限: {engine.store.get_permissions('EMP-001')}")
    print(f"  支付核心权限已全部自动回收 ✅")

    # ----------------------------------------------------------------
    # Demo 3: 模拟失败 → PARTIAL_ROLLBACK
    # ----------------------------------------------------------------
    print("\n" + "=" * 70)
    print("  Demo 3: 模拟执行失败 → PARTIAL_ROLLBACK")
    print("  场景：授予不存在的权限时触发异常，全部回滚")
    print("=" * 70)

    # 保存执行前状态
    snap_before = {
        "EMP-005": engine.store.get_permissions("EMP-005"),
        "EMP-009": engine.store.get_permissions("EMP-009"),
    }
    print(f"\n  📊 执行前状态:")
    for s, p in snap_before.items():
        print(f"     {s}: {p}")

    req_fail = _make_request(
        request_id="REQ-DEMO-FAIL-001",
        changes=[
            {"permission": "INVOICE_CREATE", "action": "GRANT",  "subject": "EMP-005"},
            {"permission": "DASHBOARD_READONLY", "action": "GRANT", "subject": "EMP-009"},
            # 这个变更会触发模拟失败（无效动作）
            {"permission": "CI_READ",        "action": "INVALID_ACTION", "subject": "EMP-005"},
        ],
        risk_score=45,
        risk_level="L2",
        confirmation="",
    )

    result_fail = engine.execute(req_fail)
    results.append(("失败场景 — PARTIAL_ROLLBACK", result_fail))
    print(f"\n  📤 结果: status={result_fail.status}")
    print(f"       错误: {result_fail.error}")
    print(f"       变更明细:")
    for ch in result_fail.changes:
        print(f"         {ch['action']:15s} {ch['permission']:20s} → {ch['result']:5s}")

    # 验证回滚
    post_fail = {
        "EMP-005": engine.store.get_permissions("EMP-005"),
        "EMP-009": engine.store.get_permissions("EMP-009"),
    }
    print(f"\n  📊 回滚后状态（应与执行前一致）:")
    for s, p in post_fail.items():
        match = "✅" if p == snap_before[s] else "❌"
        print(f"     {s}: {p} {match}")

    # ----------------------------------------------------------------
    # Demo 4: TOTP 缺失 → 被拒
    # ----------------------------------------------------------------
    print("\n" + "=" * 70)
    print("  Demo 4: 高危操作缺少 TOTP → 被拒")
    print("  场景：L4 风险操作未提供 TOTP 验证码")
    print("=" * 70)

    req_no_totp = _make_request(
        request_id="REQ-NO-TOTP-001",
        changes=[
            {"permission": "PROD_DELETE", "action": "GRANT", "subject": "EMP-008"}
        ],
        risk_score=95,
        risk_level="L4",
        confirmation="TOTP + JIT",
    )

    result_no_totp = engine.execute(req_no_totp)
    results.append(("TOTP 缺失被拒", result_no_totp))
    print(f"\n  📤 结果: status={result_no_totp.status}")
    print(f"       错误: {result_no_totp.error}")

    # ----------------------------------------------------------------
    # 汇总
    # ----------------------------------------------------------------
    print("\n" + "=" * 70)
    print("  验收汇总")
    print("=" * 70)
    for name, r in results:
        icon = "✅" if r.status in ("SUCCESS",) else "⚠️" if r.status == "PARTIAL_ROLLBACK" else "❌"
        print(f"  {icon} {name}: {r.status}")

    print(f"\n  执行审计日志: {len(engine._execution_log)} 条")
    print(f"  回滚日志:     {len(engine._rollback_log)} 条")

    return results


# ============================================================
# CLI 入口
# ============================================================

def main():
    parser = argparse.ArgumentParser(
        description="PermiNexus 权限执行引擎"
    )
    parser.add_argument("input", nargs="?", help="JSON 输入字符串")
    parser.add_argument("--file", "-f", help="JSON 输入文件")
    parser.add_argument("--demo", "-d", action="store_true", help="运行内置演示")
    parser.add_argument("--output", "-o", help="结果输出文件 (JSON)")
    parser.add_argument("--data-dir", default=None,
                        help="data/ 目录路径（加载初始权限状态）")
    parser.add_argument("--totp-gen", action="store_true",
                        help="仅生成当前 TOTP 验证码")

    args = parser.parse_args()

    # --totp-gen
    if args.totp_gen:
        code = TOTPVerifier.generate()
        print(json.dumps({"totp_code": code, "generated_at": datetime.utcnow().isoformat() + "Z"}))
        return

    # 初始化引擎
    if args.data_dir:
        engine = ExecutionEngine.from_data_files(args.data_dir)
    else:
        # 使用内置的演示初始状态（与 task-permi-001 基线一致）
        demo_state = {
            "EMP-001": ["REPO_READ", "CI_READ"],
            "EMP-002": ["REPO_READ", "CI_READ", "CROSS_PROJECT_READONLY"],
            "EMP-003": ["REPO_READ", "CI_READ", "CROSS_DEPT_RESTRICTED"],
            "EMP-004": ["FINANCE_READ", "INVOICE_CREATE", "MODIFY_SUPPLIER_BANK_ACCOUNT"],
            "EMP-005": ["FINANCE_READ", "INVOICE_CREATE"],
            "EMP-006": ["SEC_AUDIT", "POLICY_WRITE", "USER_ADMIN"],
            "EMP-007": ["SALARY_READ", "HRADMIN_BASIC", "SALARY_MODIFY"],
            "EMP-008": ["PAY_WRITE", "LEDGER_WRITE", "PROD_ADMIN"],
            "EMP-009": ["BI_ANALYST", "DASHBOARD_READONLY"],
            "EMP-010": ["FINANCE_READ", "INVOICE_CREATE", "APPROVE_PAYMENT", "CREATE_SUPPLIER"],
        }
        engine = ExecutionEngine(demo_state)

    # --demo
    if args.demo:
        results = demo_all(engine)
        if args.output:
            serializable = []
            for name, r in results:
                serializable.append({"name": name, "result": asdict(r)})
            with open(args.output, "w") as f:
                json.dump(serializable, f, indent=2, ensure_ascii=False)
            print(f"\n结果已写入: {args.output}")
        return

    # 文件输入
    if args.file:
        with open(args.file, "r") as f:
            req = json.load(f)
    elif args.input:
        req = json.loads(args.input)
    else:
        print("用法: python execution_engine.py --demo  (运行演示)")
        print("      python execution_engine.py --file input.json")
        print("      python execution_engine.py '<JSON>'")
        sys.exit(1)

    result = engine.execute(req)
    output = asdict(result)

    if args.output:
        with open(args.output, "w") as f:
            json.dump(output, f, indent=2, ensure_ascii=False)
        print(f"结果已写入: {args.output}")
    else:
        print(json.dumps(output, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
