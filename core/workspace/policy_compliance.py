#!/usr/bin/env python3
"""
Policy Compliance Determination Engine
======================================
PermiNexus Policy Brain — 权限变更合规判定模块。

输入：(角色/申请人, 目标权限, 场景)
输出：合规判定 + 制度依据 + 可追溯引用

双引擎策略：
  方案 A（优先）：MCP query_policy — GraphRAG 全局图谱推理
  方案 B（兜底）：本地知识库 — policy_knowledge_base.md + policy_docs.md
"""
import json
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Optional

# Import MCP client (in same directory)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mcp_client import query_policy


# ─────────────────────────────────────────────────────────────
# 数据模型
# ─────────────────────────────────────────────────────────────

@dataclass
class PolicyReference:
    """一条可追溯的制度依据引用。"""
    source_type: str         # "GraphRAG Report", "policy_docs.md", "policy_knowledge_base.md"
    reference_id: str        # 如 "SOD-03", "Reports(8)", "PERMISSION_CHANGE_POLICY"
    content: str             # 条款摘要
    detail: str = ""         # 更详细的条款文本


@dataclass
class ComplianceResult:
    """合规判定结果。"""
    approved: bool
    decision_type: str       # "自动通过" | "单点审批" | "并行审批" | "多方审批+JIT" | "拒绝"
    risk_level: str          # "低" | "中" | "高" | "极高"
    risk_score_range: str    # "0-29" | "30-59" | "60-79" | "80-100"
    summary: str
    references: list = field(default_factory=list)  # List[PolicyReference]
    mcp_response: Optional[str] = None  # 方案 A 原始响应（调试用）


# ─────────────────────────────────────────────────────────────
# 本地制度知识索引（方案 B）
# ─────────────────────────────────────────────────────────────

# SoD 硬性禁配表
SOD_RULES = {
    "SOD-01": {
        "description": "修改供应商银行账户 不可与 发起付款 或 审批付款 同时授予",
        "conflicts": [
            ("MODIFY_SUPPLIER_BANK_ACCOUNT", "INITIATE_PAYMENT"),
            ("MODIFY_SUPPLIER_BANK_ACCOUNT", "APPROVE_PAYMENT"),
        ],
        "action": "拒绝 - 需安全委员会特批 + CISO 审批",
    },
    "SOD-02": {
        "description": "创建供应商 不可与 审批付款 同时授予",
        "conflicts": [("CREATE_SUPPLIER", "APPROVE_PAYMENT")],
        "action": "拒绝 - 需安全委员会特批 + CISO 审批",
    },
    "SOD-03": {
        "description": "付款执行 不可与 付款审批 同时授予",
        "conflicts": [("PAYMENT_EXECUTION", "PAYMENT_APPROVAL")],
        "action": "拒绝 - 需安全委员会特批 + CISO 审批",
    },
    "SOD-04": {
        "description": "薪酬数据读取 不可与 薪酬数据修改 同时授予",
        "conflicts": [("SALARY_DATA_READ", "SALARY_DATA_MODIFY")],
        "action": "拒绝 - 需安全委员会特批 + CISO 审批",
    },
    "SOD-05": {
        "description": "权限授予 不可与 权限审批 同时授予（自授权限）",
        "conflicts": [("PERMISSION_GRANT", "PERMISSION_APPROVAL")],
        "action": "拒绝 - 需安全委员会特批 + CISO 审批",
    },
    "SOD-06": {
        "description": "生产数据库写入 不可与 生产数据库审计 同时授予",
        "conflicts": [("PRODUCTION_DATABASE_WRITE", "PRODUCTION_DATABASE_AUDIT")],
        "action": "拒绝 - 需安全委员会特批 + CISO 审批",
    },
}

# 权限别名映射（解决同一权限不同名称的问题）
PERMISSION_ALIASES = {
    "SALARY_READ": "SALARY_DATA_READ",
    "SALARY_DATA_READ": "SALARY_READ",
    "SALARY_MODIFY": "SALARY_DATA_MODIFY",
    "SALARY_DATA_MODIFY": "SALARY_MODIFY",
}

# 角色-权限-数据等级基线
ROLE_BASELINE = {
    "BI_ROLE":          {"permissions": ["BI_ANALYST", "DASHBOARD_READONLY"], "data_level": "L2", "risk_base": "低"},
    "FIN_ROLE":         {"permissions": ["FINANCE_READ", "INVOICE_CREATE"], "data_level": "L3", "risk_base": "中"},
    "DEV_ROLE":         {"permissions": ["REPO_READ", "CI_READ"], "data_level": "L2", "risk_base": "低"},
    "PAY_CORE_ROLE":    {"permissions": ["PAY_WRITE", "LEDGER_WRITE", "PROD_ADMIN"], "data_level": "L4", "risk_base": "极高"},
    "SEC_ROLE":         {"permissions": ["SEC_AUDIT", "POLICY_WRITE", "USER_ADMIN"], "data_level": "L4", "risk_base": "极高"},
    "SALARY_ROLE":      {"permissions": ["SALARY_READ", "HRADMIN_BASIC"], "data_level": "L3", "risk_base": "中"},
}

# 数据等级 → 审批要求
DATA_LEVEL_REQUIREMENTS = {
    "L1": {"desc": "公开", "approval": "无需审批", "extra": ""},
    "L2": {"desc": "内部", "approval": "自动执行/事后通知", "extra": ""},
    "L3": {"desc": "敏感", "approval": "数据Owner审批 + 季度认证", "extra": "访问日志保留≥365天"},
    "L4": {"desc": "高敏感", "approval": "安全委员会审批 + 强认证(TOTP/生物识别)", "extra": "最小权限 + 访问日志保留≥365天"},
}

# 权限变更风险分级
RISK_TIERS = {
    (0, 29):   {"level": "低",   "action": "自动执行，事后通知", "rule": "LOW_RISK_AUTO_EXECUTION"},
    (30, 59):  {"level": "中",   "action": "直属负责人或资源Owner单点审批", "rule": "MEDIUM_RISK_SINGLE_APPROVAL"},
    (60, 79):  {"level": "高",   "action": "资源Owner + 安全Owner并行审批", "rule": "HIGH_RISK_PARALLEL_APPROVAL"},
    (80, 100): {"level": "极高", "action": "阻断或强制多方审批+TOTP+短时JIT", "rule": "CRITICAL_RISK_BLOCK_OR_MULTI_APPROVAL"},
}

# 治理领域报告 → 索引（用于快速关键词匹配）
COMMUNITY_INDEX = {
    "PAY_WRITE":           (8,  "PAY_CORE_ROLE: Critical Payment System Access"),
    "PAY_CORE_ROLE":       (8,  "PAY_CORE_ROLE: Critical Payment System Access"),
    "LEDGER_WRITE":        (8,  "PAY_CORE_ROLE: Critical Payment System Access"),
    "PROD_ADMIN":          (8,  "PAY_CORE_ROLE: Critical Payment System Access"),
    "SUPER_ADMIN":         (17, "Permission Change Policy and Critical Super Admin Blocking"),
    "SOD-01":              (10, "Segregation of Duties Conflict: MODIFY_SUPPLIER_BANK_ACCOUNT and INITIATE_PAYMENT"),
    "SOD-02":              (11, "SOD-02 Conflict: CREATE_SUPPLIER and APPROVE_PAYMENT"),
    "SOD-03":              (9,  "SOD-03: Payment Execution and Approval Segregation"),
    "SOD-04":              (13, "Separation of Duty Constraint SOD-04 for Salary Data Permissions"),
    "SOD-05":              (4,  "SOD-05: Segregation of Duties for PERMISSION_GRANT and PERMISSION_APPROVAL"),
    "L4_LEAST_PRIVILEGE":  (7,  "Data Classification and Access Control for Highly Sensitive Financial Information"),
    "PERMISSION_CHANGE":   (5,  "Risk-Based Permission Change Policy and Approval Roles"),
    "HARD_SOD":            (2,  "Hard SoD Conflict Resolution and P8 Restricted Extension Approval Governance"),
    "SEC_ROLE":            (6,  "SEC_ROLE Administrative Privileges"),
    "SALARY_ROLE":         (1,  "SALARY_ROLE and Its Permissions"),
    "FIN_ROLE":            (7,  "Data Classification and Access Control for Highly Sensitive Financial Information"),
    "SOFT_CONFLICT":       (5,  "Risk-Based Permission Change Policy and Approval Roles"),
    "JIT":                 (5,  "Risk-Based Permission Change Policy and Approval Roles"),
}


# ─────────────────────────────────────────────────────────────
# 方案 B：本地知识库合规判定
# ─────────────────────────────────────────────────────────────

def _estimate_risk_score(role: str, target_perm: str, data_level: str, role_baseline_risk: str) -> int:
    """根据角色、权限、数据等级估算风险分数。"""
    score = 0

    # 数据等级影响
    if data_level == "L4":
        score += 60
    elif data_level == "L3":
        score += 40
    else:
        score += 10

    # 角色基线风险
    risk_map = {"低": 5, "中": 15, "高": 25, "极高": 30}
    score += risk_map.get(role_baseline_risk, 10)

    # 是否涉及生产/管理权限
    high_risk_perms = {"PROD_ADMIN", "USER_ADMIN", "POLICY_WRITE", "SUPER_ADMIN",
                       "LEDGER_WRITE", "PAY_WRITE", "SEC_AUDIT"}
    if target_perm.upper() in high_risk_perms:
        score += 10

    # SCENARIO boost
    if role == "SUPER_ADMIN":
        score = 100  # SUPER_ADMIN 直接封顶

    return min(score, 100)


def _check_sod_conflict(role: str, target_perm: str, existing_perms: list) -> Optional[dict]:
    """检查目标权限是否与角色已有权限产生 SoD 冲突（含别名匹配）。"""
    # 展开权限别名
    all_perms = set()
    for p in existing_perms + [target_perm.upper()]:
        all_perms.add(p)
        alias = PERMISSION_ALIASES.get(p)
        if alias:
            all_perms.add(alias)

    for sod_id, rule in SOD_RULES.items():
        for p1, p2 in rule["conflicts"]:
            if p1 in all_perms and p2 in all_perms:
                return {
                    "sod_id": sod_id,
                    "description": rule["description"],
                    "action": rule["action"],
                }
    return None


def local_compliance_check(role: str, target_perm: str, scenario: str = "") -> ComplianceResult:
    """基于本地制度知识库进行合规判定（方案 B）。"""
    refs = []

    # 1. 查找角色基线
    role_info = ROLE_BASELINE.get(role.upper())

    # 2. 如果角色已存在，检查是否为目标权限已在基线中
    if role_info and target_perm.upper() in [p.upper() for p in role_info["permissions"]]:
        # 该权限已在角色基线中（基线匹配）
        data_level = role_info["data_level"]
        level_info = DATA_LEVEL_REQUIREMENTS.get(data_level, DATA_LEVEL_REQUIREMENTS["L2"])

        if data_level == "L2":
            return ComplianceResult(
                approved=True,
                decision_type="自动通过",
                risk_level="低",
                risk_score_range="0-29",
                summary=f"{role} 的 {target_perm} 属于岗位基线权限，数据等级 {data_level}({level_info['desc']})，自动执行。",
                references=[
                    PolicyReference("policy_docs.md", "岗位-角色-权限基线",
                                    f"{role} 基线权限包含 {target_perm}，数据等级 {data_level}"),
                    PolicyReference("policy_docs.md", "低风险自动执行(L1)",
                                    "基线匹配的标准权限开通：自动执行，事后通知（风险评分 0-29）"),
                    PolicyReference("policy_docs.md", f"数据等级 {data_level}",
                                    f"{level_info['desc']}：{level_info['approval']}"),
                ],
            )
        elif data_level in ("L3", "L4"):
            risk_score = 40 if data_level == "L3" else 60
            tier = _get_tier(risk_score)
            return ComplianceResult(
                approved=True,
                decision_type=tier["action"],
                risk_level=tier["level"],
                risk_score_range=f"{risk_score}-{risk_score+10}",
                summary=f"{role} 的 {target_perm} 属于基线权限但数据等级 {data_level}({level_info['desc']})，需 {tier['action']}。",
                references=[
                    PolicyReference("policy_docs.md", "岗位-角色-权限基线",
                                    f"{role} 基线权限包含 {target_perm}，数据等级 {data_level}"),
                    PolicyReference("policy_docs.md", tier["rule"],
                                    f"风险评分 {risk_score}：{tier['action']}"),
                    PolicyReference("policy_docs.md", f"数据等级 {data_level}",
                                    f"{level_info['desc']}：{level_info['approval']}"),
                ],
            )

    # 3. 非基线权限 — 基础评估
    data_level = role_info["data_level"] if role_info else "L3"
    level_info = DATA_LEVEL_REQUIREMENTS.get(data_level, DATA_LEVEL_REQUIREMENTS["L3"])
    risk_base = role_info["risk_base"] if role_info else "中"

    if role_info:
        refs.append(PolicyReference(
            "policy_docs.md", "岗位-角色-权限基线",
            f"{role}: 基线权限={role_info['permissions']}, 数据等级={data_level}"
        ))

    # 4. SoD 冲突检查
    existing_perms = role_info["permissions"] if role_info else []
    sod_conflict = _check_sod_conflict(role, target_perm, existing_perms)
    if sod_conflict:
        refs.append(PolicyReference(
            "policy_docs.md", sod_conflict["sod_id"],
            sod_conflict["description"]
        ))
        refs.append(PolicyReference(
            "policy_docs.md", "SoD 冲突处置",
            "命中硬性禁配：直接阻断，权限不得授予，需安全委员会特批并经企业 CISO 审批"
        ))
        return ComplianceResult(
            approved=False,
            decision_type="拒绝",
            risk_level="极高",
            risk_score_range="80-100",
            summary=f"SoD 冲突({sod_conflict['sod_id']})：{sod_conflict['description']}。{sod_conflict['action']}",
            references=refs,
        )

    # 5. 风险评分
    risk_score = _estimate_risk_score(role, target_perm, data_level, risk_base)
    tier = _get_tier(risk_score)

    refs.append(PolicyReference(
        "policy_docs.md", tier["rule"],
        f"风险评分 {risk_score}：{tier['action']}"
    ))
    refs.append(PolicyReference(
        "policy_docs.md", f"数据等级 {data_level}",
        f"{level_info['desc']}：{level_info['approval']}"
    ))

    # 6. 检查治理领域索引
    for kw, (cid, title) in COMMUNITY_INDEX.items():
        if kw.lower() in role.lower() or kw.lower() in target_perm.lower():
            refs.append(PolicyReference(
                "policy_knowledge_base.md",
                f"治理领域 {cid}: {title}",
                f"GraphRAG 社区报告 #{cid}"
            ))

    is_approved = tier["level"] != "极高" or "阻断" not in tier["action"]
    if risk_score >= 80:
        is_approved = False

    return ComplianceResult(
        approved=is_approved,
        decision_type=tier["action"],
        risk_level=tier["level"],
        risk_score_range=f"{risk_score}-{risk_score+10}" if risk_score < 80 else "80-100",
        summary=f"{role} 申请 {target_perm}：风险评分 {risk_score}({tier['level']})，{tier['action']}。",
        references=refs,
    )


def _get_tier(score: int) -> dict:
    for (lo, hi), tier in RISK_TIERS.items():
        if lo <= score <= hi:
            return tier
    return RISK_TIERS[(80, 100)]


# ─────────────────────────────────────────────────────────────
# 方案 A：MCP GraphRAG 动态推理
# ─────────────────────────────────────────────────────────────

def mcp_compliance_check(role: str, target_perm: str, scenario: str = "") -> Optional[ComplianceResult]:
    """
    调用 MCP query_policy 进行 GraphRAG 推理（方案 A）。
    返回 None 表示 MCP 不可用。
    """
    query = f"{role} 申请 {target_perm} 是否需要审批，风险如何？" if not scenario else f"{role} 申请 {target_perm}，场景：{scenario}。请做合规判定并评估风险"
    try:
        resp = query_policy(query)
    except Exception as e:
        print(f"[MCP] query_policy 调用失败: {e}", file=sys.stderr)
        return None

    if "error" in resp:
        print(f"[MCP] 错误: {resp['error']}", file=sys.stderr)
        return None

    # 解析 MCP 响应
    try:
        content = resp.get("result", {}).get("content", [])
        if not content:
            return None
        text_data = content[0].get("text", "{}")
        inner = json.loads(text_data)
        answer = inner.get("data", {}).get("answer", "")
    except (json.JSONDecodeError, KeyError, IndexError):
        return None

    if not answer:
        return None

    # 从 MCP 回答中提取关键信息用于构建引用
    refs = [
        PolicyReference(
            "GraphRAG query_policy",
            f"MCP mcp-policy-rag",
            "GraphRAG 全局图谱推理结果",
            answer[:500] + ("..." if len(answer) > 500 else ""),
        )
    ]

    # 解析 Reports 引用
    report_ids = re.findall(r'Reports\s*\((\d+(?:,\d+)*)\)', answer)
    for ids in report_ids:
        for rid in ids.split(","):
            rid = rid.strip()
            refs.append(PolicyReference(
                "GraphRAG Report",
                f"Reports({rid})",
                f"制度图谱社区报告 #{rid}",
            ))

    # 基本判定逻辑：从答案中推断
    # MCP 的"必然需要审批"不等于"拒绝"，需要审批也可以最终通过
    # 但 "不合规"、"直接阻断"、"硬性禁配" 明确表示拒绝
    is_blocked = ("直接阻断" in answer or "硬性禁配" in answer or
                  "不合规" in answer or "不得授予" in answer or
                  "HARD_SOD" in answer.upper())
    approved = not is_blocked

    # 推断决策类型
    if "多级审批" in answer or "多方审批" in answer:
        decision_type = "多方审批+TOTP+短时JIT"
    elif "并行审批" in answer:
        decision_type = "资源Owner + 安全Owner并行审批"
    elif "单一审批" in answer or "单点审批" in answer:
        decision_type = "单一审批（直属负责人/资源Owner）"
    else:
        decision_type = "需审批（参考本地制度库）"

    # 推断风险等级
    if "关键风险" in answer or is_blocked:
        risk_level = "极高"
    elif "高风险" in answer:
        risk_level = "高"
    elif "中风险" in answer:
        risk_level = "中"
    else:
        risk_level = "高（推定）"

    return ComplianceResult(
        approved=approved,
        decision_type=decision_type,
        risk_level=risk_level,
        risk_score_range="待定(GraphRAG)",
        summary=f"[GraphRAG增强] {role} 申请 {target_perm}：风险{risk_level}，需{decision_type}。",
        references=refs,
        mcp_response=answer,
    )


# ─────────────────────────────────────────────────────────────
# 双引擎合规判定入口
# ─────────────────────────────────────────────────────────────

def determine_compliance(role: str, target_perm: str, scenario: str = "") -> ComplianceResult:
    """
    双引擎合规判定：
    1. 优先调用方案 A（MCP GraphRAG）获取动态推理
    2. 兜底使用方案 B（本地知识库）快速判定
    3. 方案 A 的结果作为补充引用合并到最终结果
    """
    # 先做本地判定（方案 B）
    local_result = local_compliance_check(role, target_perm, scenario)

    # 尝试 MCP（方案 A）
    mcp_result = mcp_compliance_check(role, target_perm, scenario)

    if mcp_result and mcp_result.mcp_response:
        # 合并 MCP 引用到本地结果
        local_result.references.extend(mcp_result.references)
        local_result.mcp_response = mcp_result.mcp_response

        # MCP 可以升级风险判定和决策类型
        risk_order = {"低": 0, "中": 1, "高": 2, "极高": 3}
        if risk_order.get(mcp_result.risk_level, 0) > risk_order.get(local_result.risk_level, 0):
            local_result.risk_level = mcp_result.risk_level
            local_result.decision_type = mcp_result.decision_type
            local_result.summary += f"\n  [MCP GraphRAG 升级：风险{mcp_result.risk_level}，{mcp_result.decision_type}]"
        else:
            local_result.summary += f"\n  [MCP GraphRAG 佐证：风险{mcp_result.risk_level}，{mcp_result.decision_type}]"

        # 只有 MCP 明确说阻断时才覆盖为拒绝
        if not mcp_result.approved:
            local_result.approved = False
            local_result.decision_type = mcp_result.decision_type

    return local_result


def format_result(result: ComplianceResult) -> str:
    """格式化输出合规判定结果。"""
    lines = []
    lines.append("=" * 60)
    lines.append("  PermiNexus 权限变更合规判定报告")
    lines.append("=" * 60)
    lines.append(f"")
    lines.append(f"  合规判定：{'✅ 允许' if result.approved else '❌ 拒绝'}")
    lines.append(f"  决策类型：{result.decision_type}")
    lines.append(f"  风险等级：{result.risk_level}")
    lines.append(f"  风险评分区间：{result.risk_score_range}")
    lines.append(f"")
    lines.append(f"  摘要：{result.summary}")
    lines.append(f"")
    lines.append(f"  ── 制度依据与可追溯引用 ──")
    for i, ref in enumerate(result.references, 1):
        lines.append(f"  [{i}] [{ref.source_type}] {ref.reference_id}")
        lines.append(f"      {ref.content}")
        if ref.detail:
            lines.append(f"      详情：{ref.detail}")
    lines.append(f"")
    if result.mcp_response:
        lines.append(f"  ── MCP GraphRAG 完整推理（方案 A）──")
        lines.append(f"  {result.mcp_response}")
    lines.append("=" * 60)
    return "\n".join(lines)


# ─────────────────────────────────────────────────────────────
# CLI 入口
# ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="PermiNexus 权限变更合规判定")
    parser.add_argument("--role", required=True, help="角色/申请人，如 PAY_CORE_ROLE")
    parser.add_argument("--perm", required=True, help="目标权限，如 PAY_WRITE")
    parser.add_argument("--scenario", default="", help="场景描述（可选）")
    parser.add_argument("--json", action="store_true", help="JSON 输出")
    args = parser.parse_args()

    result = determine_compliance(args.role, args.perm, args.scenario)

    if args.json:
        output = {
            "approved": result.approved,
            "decision_type": result.decision_type,
            "risk_level": result.risk_level,
            "risk_score_range": result.risk_score_range,
            "summary": result.summary,
            "references": [
                {
                    "source_type": r.source_type,
                    "reference_id": r.reference_id,
                    "content": r.content,
                }
                for r in result.references
            ],
            "mcp_response": result.mcp_response,
        }
        print(json.dumps(output, ensure_ascii=False, indent=2))
    else:
        print(format_result(result))
