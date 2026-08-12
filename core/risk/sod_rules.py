"""
SoD (Segregation of Duties) 冲突规则定义
=========================================
基于企业 IGA 制度体系的 6 条硬性职责分离约束。
来源：policy_docs.md — 二、职责分离（SoD）规则
"""

from typing import List, Dict, Optional
from dataclasses import dataclass, field


@dataclass
class SoDRule:
    """单条 SoD 规则"""
    rule_id: str
    name: str
    conflict_perms_a: List[str]   # 冲突权限组 A（申请者已有）
    conflict_perms_b: List[str]   # 冲突权限组 B（目标/申请权限）
    severity: str                 # "HARD_BLOCK" | "ESCALATE"
    description: str
    action: str                   # 处置建议


# ============================================================
# SoD-01 ~ SoD-06 规则定义
# ============================================================

SOD_RULES: List[SoDRule] = [
    SoDRule(
        rule_id="SOD-01",
        name="供应商银行账户修改 vs 付款操作",
        conflict_perms_a=["modify_supplier_bank_account"],
        conflict_perms_b=["initiate_payment", "approve_payment", "pay_write", "pay_read"],
        severity="HARD_BLOCK",
        description=(
            "持有「修改供应商银行账户」权限的用户不得同时拥有"
            "「发起付款」「审批付款」「付款写入」或「付款读取」权限，"
            "防止恶意篡改收款账户后操作付款流程。"
        ),
        action="直接阻断；需安全委员会特批并经企业 CISO 审批后方可例外授予。"
    ),
    SoDRule(
        rule_id="SOD-02",
        name="创建供应商 vs 审批付款",
        conflict_perms_a=["create_supplier"],
        conflict_perms_b=["approve_payment"],
        severity="HARD_BLOCK",
        description=(
            "持有「创建供应商」权限的用户不得同时拥有「审批付款」权限，"
            "防止通过创建虚假供应商后自行审批付款。"
        ),
        action="直接阻断；需安全委员会特批并经企业 CISO 审批后方可例外授予。"
    ),
    SoDRule(
        rule_id="SOD-03",
        name="付款执行 vs 付款审批",
        conflict_perms_a=["execute_payment"],
        conflict_perms_b=["approve_payment"],
        severity="HARD_BLOCK",
        description=(
            "持有「付款执行」权限的用户不得同时拥有「付款审批」权限，"
            "同一人不得既发起又审批付款流程。"
        ),
        action="直接阻断；需安全委员会特批并经企业 CISO 审批后方可例外授予。"
    ),
    SoDRule(
        rule_id="SOD-04",
        name="薪酬数据读取 vs 薪酬数据修改",
        conflict_perms_a=["salary_read"],
        conflict_perms_b=["salary_modify"],
        severity="HARD_BLOCK",
        description=(
            "持有「薪酬数据读取」权限的用户不得同时拥有「薪酬数据修改」权限，"
            "防止未经授权的薪酬数据篡改。"
        ),
        action="直接阻断；需安全委员会特批并经企业 CISO 审批后方可例外授予。"
    ),
    SoDRule(
        rule_id="SOD-05",
        name="权限授予 vs 权限审批（自授权限）",
        conflict_perms_a=["grant_permission"],
        conflict_perms_b=["approve_permission"],
        severity="HARD_BLOCK",
        description=(
            "持有「权限授予」权限的用户不得同时拥有「权限审批」权限，"
            "防止自授权限提权。"
        ),
        action="直接阻断；需安全委员会特批并经企业 CISO 审批后方可例外授予。"
    ),
    SoDRule(
        rule_id="SOD-06",
        name="生产数据库写入 vs 生产数据库审计",
        conflict_perms_a=["prod_db_write"],
        conflict_perms_b=["prod_db_audit"],
        severity="HARD_BLOCK",
        description=(
            "持有生产数据库写入权限的用户不得同时拥有生产数据库审计权限，"
            "防止操作者自行审计/掩盖操作痕迹。"
        ),
        action="直接阻断；需安全委员会特批并经企业 CISO 审批后方可例外授予。"
    ),
]


def detect_sod_conflicts(
    existing_perms: List[str],
    target_perm: str,
) -> List[Dict]:
    """
    检测 SoD 冲突。

    Args:
        existing_perms: 申请者当前已持有的权限列表
        target_perm: 申请的目标权限

    Returns:
        list of conflict dicts:
        [
            {
                "pair": ("MODIFY_SUPPLIER_BANK_ACCOUNT", "APPROVE_PAYMENT"),
                "rule": "SOD-01",
                "description": "...",
                "severity": "HARD_BLOCK",
                "action": "..."
            },
            ...
        ]
    """
    conflicts = []
    # Normalize to lowercase for case-insensitive comparison
    existing_set = set(p.lower() for p in existing_perms)
    target_lower = target_perm.lower()

    for rule in SOD_RULES:
        # Check both directions:
        # Direction 1: existing perm is in group A, target perm is in group B
        for perm_a in rule.conflict_perms_a:
            if perm_a in existing_set:
                if target_lower in rule.conflict_perms_b:
                    conflicts.append({
                        "pair": (perm_a, target_lower),
                        "rule": rule.rule_id,
                        "name": rule.name,
                        "description": rule.description,
                        "severity": rule.severity,
                        "action": rule.action,
                    })
        # Direction 2: existing perm is in group B, target perm is in group A
        for perm_b in rule.conflict_perms_b:
            if perm_b in existing_set:
                if target_lower in rule.conflict_perms_a:
                    conflicts.append({
                        "pair": (perm_b, target_lower),
                        "rule": rule.rule_id,
                        "name": rule.name,
                        "description": rule.description,
                        "severity": rule.severity,
                        "action": rule.action,
                    })

    return conflicts


def has_severe_sod_conflict(conflicts: List[Dict]) -> bool:
    """是否存在严重 SoD 冲突（HARD_BLOCK 级别）"""
    return any(c["severity"] == "HARD_BLOCK" for c in conflicts)
