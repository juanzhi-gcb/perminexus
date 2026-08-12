#!/usr/bin/env python3
"""
PermiNexus 风险智能引擎（Risk Intelligence Engine）
===================================================
动态风险评分 0-100 + SoD 冲突路径检测。

用法:
    python risk_engine.py '<JSON_INPUT>'
    python risk_engine.py --file input.json
    python risk_engine.py --demo      # 运行内置演示用例

架构:
    硬规则优先 → SoD 冲突检测 → 多因子加权评分 → 可解释输出
"""

import json
import sys
from typing import List, Dict, Optional, Any

from sod_rules import detect_sod_conflicts, has_severe_sod_conflict, SOD_RULES


# ============================================================
# 权限分类体系
# ============================================================

# --- 数据密级映射 (L1-L4) ---
# 未在映射表中的权限默认按 L3（敏感）处理
PERMISSION_DATA_LEVEL: Dict[str, int] = {
    # L1 公开
    "dashboard_readonly": 1,
    # L2 内部
    "bi_analyst": 2,
    "repo_read": 2,
    "ci_read": 2,
    # L3 敏感
    "finance_read": 3,
    "invoice_create": 3,
    "salary_read": 3,
    "hradmin_basic": 3,
    "create_supplier": 3,
    # L4 高敏感
    "pay_write": 4,
    "pay_read": 4,
    "ledger_write": 4,
    "prod_admin": 4,
    "sec_audit": 4,
    "policy_write": 4,
    "user_admin": 4,
    "modify_supplier_bank_account": 4,
    "initiate_payment": 4,
    "approve_payment": 4,
    "execute_payment": 4,
    "salary_modify": 4,
    "grant_permission": 4,
    "approve_permission": 4,
    "prod_db_write": 4,
    "prod_db_audit": 4,
    "prod_delete": 4,
    "super_admin": 4,
}

# --- 权限敏感度 ---
# critical: 超级管理/高危破坏性操作（直接阻断候选）
# high_risk: 支付/薪酬/权限管理类
# sensitive: 写入/审批类
# standard: 只读/常规操作
PERMISSION_SENSITIVITY: Dict[str, str] = {
    # Critical — 直接阻断候选
    "super_admin": "critical",
    "prod_admin": "critical",
    "prod_delete": "critical",
    "prod_db_write": "critical",
    "user_admin": "critical",
    "grant_permission": "critical",
    "approve_permission": "critical",
    # High-risk — 支付/薪酬/数据库
    "pay_write": "high_risk",
    "pay_read": "high_risk",
    "ledger_write": "high_risk",
    "modify_supplier_bank_account": "high_risk",
    "initiate_payment": "high_risk",
    "approve_payment": "high_risk",
    "execute_payment": "high_risk",
    "salary_read": "high_risk",
    "salary_modify": "high_risk",
    "policy_write": "high_risk",
    "sec_audit": "high_risk",
    "prod_db_audit": "high_risk",
    # Sensitive — 写入/审批
    "invoice_create": "sensitive",
    "create_supplier": "sensitive",
    "finance_read": "sensitive",
    "hradmin_basic": "sensitive",
    # Standard
    "bi_analyst": "standard",
    "dashboard_readonly": "standard",
    "repo_read": "standard",
    "ci_read": "standard",
}

# --- 硬阻断权限列表 ---
# 这些权限的授予请求直接阻断，不进入评分流程
HARD_BLOCK_PERMISSIONS = [
    "super_admin",
    "prod_delete",
]

# ============================================================
# 评分因子权重
# ============================================================

# 数据密级 → 风险分
DATA_LEVEL_SCORE = {1: 0, 2: 5, 3: 15, 4: 30}

# 权限敏感度 → 风险分
SENSITIVITY_SCORE = {
    "standard": 0,
    "sensitive": 10,
    "high_risk": 20,
    "critical": 35,
}

# SoD 冲突加分（触发即起步 80 关键风险）
SOD_CONFLICT_SCORE = 40
SOD_CONFLICT_FLOOR = 80

# 权限集中度（已有权限数量 → 风险分）
PERM_CONCENTRATION_THRESHOLDS = [
    (0, 0),     # 0-2 项：不加分
    (3, 5),     # 3-5 项：+5
    (6, 10),    # 6-9 项：+10
    (10, 15),   # 10+ 项：+15
]

# ============================================================
# 风险等级 → 决策映射
# ============================================================

RISK_LEVEL_MAP = [
    (0,  29, "L1", "低风险", "auto_approve",    "自动执行，事后通知"),
    (30, 59, "L2", "中风险", "single_approval",  "直属负责人或资源Owner单点审批"),
    (60, 79, "L3", "高风险", "parallel_approval","资源Owner + 安全Owner并行审批"),
    (80, 100,"L4", "关键风险","multi_approval",  "多方审批 + TOTP + JIT（或直接阻断）"),
]


def classify_risk(score: int) -> Dict[str, str]:
    """根据分数返回风险等级与决策类型"""
    for lo, hi, level, label, dtype, desc in RISK_LEVEL_MAP:
        if lo <= score <= hi:
            return {
                "risk_level": level,
                "risk_label": label,
                "decision_type": dtype,
                "decision_desc": desc,
            }
    # 超出范围（不应发生）
    return {
        "risk_level": "L4",
        "risk_label": "关键风险",
        "decision_type": "block",
        "decision_desc": "直接阻断",
    }


def get_data_level(perm: str) -> int:
    """获取权限的数据密级，默认 L3"""
    return PERMISSION_DATA_LEVEL.get(perm.lower(), 3)


def get_sensitivity(perm: str) -> str:
    """获取权限敏感度，默认 sensitive"""
    return PERMISSION_SENSITIVITY.get(perm.lower(), "sensitive")


def calc_concentration_score(existing_count: int) -> tuple:
    """计算权限集中度风险分"""
    score = 0
    for threshold, pts in reversed(PERM_CONCENTRATION_THRESHOLDS):
        if existing_count >= threshold:
            score = pts
            break
    return score, f"已有 {existing_count} 项权限"


# ============================================================
# 主评估函数
# ============================================================

def evaluate_risk(
    role: str,
    target_perm: str,
    existing_perms: List[str],
    applicant_level: Optional[str] = None,
) -> Dict[str, Any]:
    """
    对权限申请进行综合风险评估。

    Args:
        role: 申请者当前角色（如 PAY_CORE_ROLE）
        target_perm: 目标权限（如 PAY_WRITE）
        existing_perms: 申请者已有的权限列表
        applicant_level: 申请者职级（P6-P10），可选

    Returns:
        {
            "score": int,
            "risk_level": str,
            "risk_label": str,
            "decision_type": str,
            "decision_desc": str,
            "is_blocked": bool,
            "reasons": [{"factor": str, "score": int, "reason": str}, ...],
            "sod_conflicts": [{"pair": tuple, "rule": str, ...}, ...],
        }
    """
    reasons: List[Dict[str, Any]] = []
    sod_conflicts: List[Dict[str, Any]] = []
    target_perm_lower = target_perm.lower()

    # ============================================================
    # 硬阻断规则（优先级最高，短路返回）
    # ============================================================

    if target_perm_lower in HARD_BLOCK_PERMISSIONS:
        return {
            "score": 100,
            "risk_level": "L4",
            "risk_label": "关键风险",
            "decision_type": "block",
            "decision_desc": "直接阻断 — 权限属于显式禁配对，不得授予。",
            "is_blocked": True,
            "block_reason": f"权限 '{target_perm}' 为系统级禁配权限，任何情况下不得通过常规流程授予。",
            "reasons": [
                {
                    "factor": "硬阻断规则",
                    "score": 100,
                    "reason": f"'{target_perm}' 属于显式禁配权限（HARD_BLOCK_PERMISSIONS），直接短路阻断，不进入评分流程。"
                }
            ],
            "sod_conflicts": [],
        }

    # ============================================================
    # SoD 冲突检测
    # ============================================================

    sod_conflicts = detect_sod_conflicts(existing_perms, target_perm_lower)
    has_sod = len(sod_conflicts) > 0
    is_severe_sod = has_severe_sod_conflict(sod_conflicts)

    if is_severe_sod:
        reasons.append({
            "factor": "SoD冲突（硬性禁配）",
            "score": SOD_CONFLICT_SCORE,
            "reason": (
                f"命中 {len(sod_conflicts)} 条硬性职责分离规则: "
                + "; ".join(
                    f"{c['rule']} ({c['pair'][0]} vs {c['pair'][1]})"
                    for c in sod_conflicts
                )
            )
        })

    # ============================================================
    # 多因子评分
    # ============================================================

    # 因子1: 数据密级
    data_level = get_data_level(target_perm_lower)
    dl_score = DATA_LEVEL_SCORE[data_level]
    reasons.append({
        "factor": "数据密级",
        "score": dl_score,
        "reason": f"目标权限 '{target_perm}' 数据密级为 L{data_level}（{['','公开','内部','敏感','高敏感'][data_level]}），计 {dl_score} 分。"
    })

    # 因子2: 权限敏感度
    sensitivity = get_sensitivity(target_perm_lower)
    sens_score = SENSITIVITY_SCORE[sensitivity]
    sens_label = {"standard": "标准", "sensitive": "敏感", "high_risk": "高危", "critical": "关键"}
    reasons.append({
        "factor": "权限敏感度",
        "score": sens_score,
        "reason": f"目标权限 '{target_perm}' 敏感度标记为 {sens_label.get(sensitivity, sensitivity)}，计 {sens_score} 分。"
    })

    # 因子3: 权限集中度（攻击面）
    existing_count = len(existing_perms)
    conc_score, conc_desc = calc_concentration_score(existing_count)
    if conc_score > 0:
        reasons.append({
            "factor": "权限集中度",
            "score": conc_score,
            "reason": f"{conc_desc}，权限集中度较高，计 {conc_score} 分。",
        })
    else:
        reasons.append({
            "factor": "权限集中度",
            "score": 0,
            "reason": f"{conc_desc}，权限集中度低，不加分。",
        })

    # 因子4: 角色风险基线（按角色预设基础分）
    role_risk_baseline = {
        "pay_core_role": 10,
        "sec_role": 10,
        "salary_role": 10,
        "fin_role": 5,
        "dev_role": 0,
        "bi_role": 0,
    }
    role_key = role.lower().replace(" ", "_")
    role_score = role_risk_baseline.get(role_key, 5)
    if role_score > 0:
        reasons.append({
            "factor": "角色风险基线",
            "score": role_score,
            "reason": f"角色 '{role}' 属于敏感岗位，基线风险 {role_score} 分。",
        })

    # 因子5: 职级越权检查
    level_score = 0
    if applicant_level:
        try:
            plevel = int(applicant_level.upper().replace("P", ""))
            if plevel <= 6 and sensitivity in ("high_risk", "critical"):
                level_score = 10
                reasons.append({
                    "factor": "职级越权",
                    "score": level_score,
                    "reason": f"申请者职级 P{plevel}，申请 {sens_label.get(sensitivity)} 权限超出职级标准范围，计 {level_score} 分。",
                })
        except ValueError:
            pass

    # ============================================================
    # 汇总总分
    # ============================================================

    total_score = dl_score + sens_score + conc_score + role_score + level_score

    if has_sod:
        total_score += SOD_CONFLICT_SCORE
        # SoD 冲突触发最低分
        if total_score < SOD_CONFLICT_FLOOR:
            total_score = SOD_CONFLICT_FLOOR

    # 上限 100
    total_score = min(total_score, 100)

    # ============================================================
    # 输出
    # ============================================================

    risk_info = classify_risk(total_score)
    block_reason = None
    is_blocked = False

    if is_severe_sod:
        is_blocked = True
        sod_ids = ", ".join(c["rule"] for c in sod_conflicts)
        block_reason = (
            f"SoD 硬性禁配冲突: {sod_ids}。"
            f"需安全委员会特批并经企业 CISO 审批后方可例外授予。"
        )
        risk_info = {
            "risk_level": "L4",
            "risk_label": "关键风险",
            "decision_type": "block",
            "decision_desc": "直接阻断 — SoD 硬性禁配，需安全委员会特批+CISO审批。",
        }

    result = {
        "score": total_score,
        "risk_level": risk_info["risk_level"],
        "risk_label": risk_info["risk_label"],
        "decision_type": risk_info["decision_type"],
        "decision_desc": risk_info["decision_desc"],
        "is_blocked": is_blocked,
        "reasons": reasons,
        "sod_conflicts": sod_conflicts,
    }
    if block_reason:
        result["block_reason"] = block_reason

    return result


# ============================================================
# CLI 入口
# ============================================================

def format_output(result: Dict[str, Any]) -> str:
    """格式化输出为可读文本"""
    lines = []
    lines.append("=" * 60)
    lines.append("  PermiNexus 风险智能引擎 — 风险评估结果")
    lines.append("=" * 60)
    lines.append(f"  风险评分:    {result['score']} / 100")
    lines.append(f"  风险等级:    {result['risk_level']}（{result['risk_label']}）")
    lines.append(f"  决策类型:    {result['decision_type']}")
    lines.append(f"  决策说明:    {result['decision_desc']}")

    if result.get("is_blocked"):
        lines.append(f"  ⛔ 阻断原因:  {result.get('block_reason', 'N/A')}")

    lines.append("")
    lines.append("-" * 60)
    lines.append("  评分因子明细:")
    lines.append("-" * 60)
    for i, reason in enumerate(result["reasons"], 1):
        lines.append(f"  [{i}] {reason['factor']}: +{reason['score']} 分")
        lines.append(f"      {reason['reason']}")

    if result["sod_conflicts"]:
        lines.append("")
        lines.append("-" * 60)
        lines.append("  SoD 冲突详情:")
        lines.append("-" * 60)
        for i, conflict in enumerate(result["sod_conflicts"], 1):
            lines.append(f"  [{i}] {conflict['rule']} — {conflict['name']}")
            lines.append(f"      冲突权限对: {conflict['pair'][0]} ⇄ {conflict['pair'][1]}")
            lines.append(f"      严重级别:   {conflict['severity']}")
            lines.append(f"      描述:       {conflict['description']}")
            lines.append(f"      处置建议:   {conflict['action']}")
    else:
        lines.append("")
        lines.append("  ✅ 未检测到 SoD 冲突。")

    lines.append("")
    lines.append("=" * 60)
    return "\n".join(lines)


DEMO_CASES = [
    {
        "name": "演示1: PAY_CORE_ROLE + PAY_WRITE（SOD-01 冲突，应≥80 关键风险）",
        "input": {
            "role": "PAY_CORE_ROLE",
            "target_perm": "PAY_WRITE",
            "existing_perms": [
                "MODIFY_SUPPLIER_BANK_ACCOUNT",
                "INITIATE_PAYMENT",
                "ledger_write",
                "finance_read",
            ],
            "applicant_level": "P7",
        },
    },
    {
        "name": "演示2: DEV_ROLE + repo_read（低风险，应自动执行）",
        "input": {
            "role": "DEV_ROLE",
            "target_perm": "repo_read",
            "existing_perms": ["ci_read", "dashboard_readonly"],
            "applicant_level": "P6",
        },
    },
    {
        "name": "演示3: FIN_ROLE + APPROVE_PAYMENT（SOD-02 冲突，已有CREATE_SUPPLIER）",
        "input": {
            "role": "FIN_ROLE",
            "target_perm": "APPROVE_PAYMENT",
            "existing_perms": ["CREATE_SUPPLIER", "invoice_create", "finance_read"],
            "applicant_level": "P7",
        },
    },
    {
        "name": "演示4: 硬阻断 — super_admin 申请",
        "input": {
            "role": "DEV_ROLE",
            "target_perm": "SUPER_ADMIN",
            "existing_perms": ["repo_read"],
            "applicant_level": "P8",
        },
    },
    {
        "name": "演示5: SEC_ROLE + user_admin（高敏感，无SoD冲突，应高风险）",
        "input": {
            "role": "SEC_ROLE",
            "target_perm": "user_admin",
            "existing_perms": ["sec_audit", "policy_write"],
            "applicant_level": "P8",
        },
    },
]


def main():
    if len(sys.argv) < 2:
        print("用法: python risk_engine.py '<JSON>' | --file <path> | --demo")
        print("  python risk_engine.py '{\"role\":\"PAY_CORE_ROLE\",\"target_perm\":\"PAY_WRITE\",\"existing_perms\":[\"MODIFY_SUPPLIER_BANK_ACCOUNT\"]}'")
        print("  python risk_engine.py --file input.json")
        print("  python risk_engine.py --demo")
        sys.exit(1)

    if sys.argv[1] == "--demo":
        for case in DEMO_CASES:
            print()
            print(f"▸ {case['name']}")
            print()
            result = evaluate_risk(**case["input"])
            print(format_output(result))
        return

    if sys.argv[1] == "--file":
        if len(sys.argv) < 3:
            print("Error: --file requires a path", file=sys.stderr)
            sys.exit(1)
        with open(sys.argv[2]) as f:
            data = json.load(f)
    else:
        raw = sys.argv[1]
        if raw == "-":
            raw = sys.stdin.read()
        data = json.loads(raw)

    result = evaluate_risk(
        role=data["role"],
        target_perm=data["target_perm"],
        existing_perms=data.get("existing_perms", []),
        applicant_level=data.get("applicant_level"),
    )
    print(format_output(result))
    print()
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
