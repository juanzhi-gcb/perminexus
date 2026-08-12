#!/usr/bin/env python3
"""
Permission Delta Calculator — PermiNexus 权限差集计算器

对给定的「当前身份」与「目标岗位角色」，计算应有权限 vs 现有权限的差集，
输出四分类建议：

  - ADD     : 新增应有但缺失的权限
  - KEEP    : 现有且应有，保留
  - DEMOTE  : 现有但应降级的权限 (写→读、管理→只读等)
  - REMOVE  : 现有但应回收的权限 (转岗/离职场景核心)

可与 `identity_context.py` 联动，也可独立使用。

Usage:
  python permission_delta.py                                      # 运行 Demo C
  python permission_delta.py --subject EMP-1001 --target PAY_CORE_ROLE
  python permission_delta.py --file input.json                    # JSON 输入
"""

import json
import argparse
import sys
from typing import Dict, List, Optional

# 尝试导入身份上下文构建器（同目录）
try:
    from identity_context import (
        build_context,
        get_role_baseline,
        get_all_roles,
        ROLES_PERMISSIONS,
    )
    _HAS_CONTEXT = True
except ImportError:
    _HAS_CONTEXT = False
    # 内置回退：最小角色基线
    ROLES_PERMISSIONS = {
        "DEV_ROLE":      ["REPO_READ", "CI_READ"],
        "PAY_CORE_ROLE": ["PAY_WRITE", "LEDGER_WRITE", "PROD_ADMIN"],
        "BI_ROLE":       ["BI_ANALYST", "DASHBOARD_READONLY"],
        "FIN_ROLE":      ["FINANCE_READ", "INVOICE_CREATE"],
        "SEC_ROLE":      ["SEC_AUDIT", "POLICY_WRITE", "USER_ADMIN"],
        "SALARY_ROLE":   ["SALARY_READ", "HRADMIN_BASIC"],
    }


# ============================================================
#  DEMOTE 映射表：权限降级规则
# ============================================================

# 当目标角色具有某资源的"只读"权限，而当前拥有"写入/管理"权限时触发 DEMOTE
DEMOTE_MAP = {
    # 写 → 读
    "REPO_WRITE":      "REPO_READ",
    "FINANCE_WRITE":   "FINANCE_READ",
    "BI_WRITE":        "BI_ANALYST",
    "PAY_WRITE":       "PAY_READ",
    "LEDGER_WRITE":    "LEDGER_READ",
    "POLICY_WRITE":    "POLICY_READ",
    "SALARY_MODIFY":   "SALARY_READ",
    "PROD_ADMIN":      "PROD_READONLY",
    "USER_ADMIN":      "USER_READONLY",
    "SEC_AUDIT_WRITE": "SEC_AUDIT_READ",
}

# 反向查：哪些权限可以被降级到某个目标权限
_READ_EQUIVALENTS = {}
for _high, _low in DEMOTE_MAP.items():
    _READ_EQUIVALENTS.setdefault(_low, []).append(_high)


def _find_demote_candidates(current_perms: List[str],
                            target_perms: List[str]) -> List[Dict]:
    """
    发现 DEMOTE 候选：
    当前持有高权限 (WRITE/ADMIN)，但目标角色只有对应的低权限 (READ)。
    """
    target_set = set(target_perms)
    demotes = []
    for c in current_perms:
        low = DEMOTE_MAP.get(c)
        if low and low in target_set:
            demotes.append({
                "permission": c,
                "demote_to": low,
                "action": "DEMOTE",
                "reason": f"{c} 在目标岗位应降级为 {low}（目标岗位仅需读取权限）",
            })
    return demotes


# ============================================================
#  Delta Calculator
# ============================================================

def compute_delta(
    current_permissions: List[str],
    target_role: str,
    current_role: Optional[str] = None,
    roles_source: Optional[Dict] = None,
) -> Dict:
    """
    计算权限差集。

    Parameters
    ----------
    current_permissions : list[str]
        当前已持有的权限列表
    target_role : str
        目标岗位角色 (如 PAY_CORE_ROLE)
    current_role : str, optional
        当前岗位角色 (用于生成更准确的 REMOVE 理由)
    roles_source : dict, optional
        角色权限外源 (覆盖内置基线)

    Returns
    -------
    dict : {
        "subject": str,
        "current_role": str,
        "target_role": str,
        "delta": [{"permission": str, "action": "ADD|KEEP|DEMOTE|REMOVE", "reason": str}]
    }
    """
    roles = roles_source or ROLES_PERMISSIONS
    target_info = roles.get(target_role, [])

    # 标准化：如果 target_info 是带 permissions 键的字典，提取权限列表
    if isinstance(target_info, dict):
        target_perms = target_info.get("permissions", [])
    elif isinstance(target_info, list):
        target_perms = target_info
    else:
        target_perms = []

    current_set = set(current_permissions)
    target_set = set(target_perms)

    delta_entries = []

    # --- ADD: 目标有，当前无 ---
    for p in sorted(target_set - current_set):
        delta_entries.append({
            "permission": p,
            "action": "ADD",
            "reason": f"{p} 是 {target_role} 基线权限，当前缺失，须新增授予",
        })

    # --- KEEP: 目标有，当前也有 ---
    for p in sorted(target_set & current_set):
        delta_entries.append({
            "permission": p,
            "action": "KEEP",
            "reason": f"{p} 在 {target_role} 基线中，当前已持有，保留",
        })

    # --- DEMOTE: 高权限 → 低权限 ---
    demote_candidates = _find_demote_candidates(current_permissions, target_perms)
    for d in demote_candidates:
        delta_entries.append(d)

    # --- REMOVE: 当前有，目标无 (且未被 DEMOTE 覆盖) ---
    demoted_perms = {d["permission"] for d in demote_candidates}
    for p in sorted(current_set - target_set - demoted_perms):
        reason_parts = [f"{p} 不在 {target_role} 基线权限中"]
        if current_role:
            reason_parts.append(f"（原 {current_role} 岗位权限）")
        reason_parts.append("，转岗后应回收")
        delta_entries.append({
            "permission": p,
            "action": "REMOVE",
            "reason": "".join(reason_parts),
        })

    result = {
        "subject": "todo",
        "current_role": current_role or "unknown",
        "target_role": target_role,
        "delta": delta_entries,
    }
    return result


def compute_delta_from_context(ctx) -> Dict:
    """
    从 IdentityContext 对象直接计算差集（需要 identity_context 模块）
    """
    result = compute_delta(
        current_permissions=ctx.current_permissions,
        target_role=ctx.target_role,
        current_role=ctx.current_role,
    )
    result["subject"] = ctx.subject
    result["context"] = ctx.to_dict()
    return result


def format_delta_table(delta: List[Dict]) -> str:
    """格式化 delta 为可读表格"""
    lines = ["{:<12} {:<30} {}".format("ACTION", "PERMISSION", "REASON")]
    lines.append("-" * 80)
    for d in delta:
        lines.append("{:<12} {:<30} {}".format(d["action"], d["permission"], d["reason"]))
    return "\n".join(lines)


def summary_stats(delta: List[Dict]) -> Dict[str, int]:
    """统计各动作数量"""
    counts = {"ADD": 0, "KEEP": 0, "DEMOTE": 0, "REMOVE": 0}
    for d in delta:
        action = d["action"]
        if action in counts:
            counts[action] += 1
    return counts


# ============================================================
#  CLI
# ============================================================

def main():
    parser = argparse.ArgumentParser(
        description="PermiNexus Permission Delta Calculator — 权限差集计算"
    )
    parser.add_argument("--subject", default="EMP-1001", help="员工 ID")
    parser.add_argument("--current-role", default="DEV_ROLE", help="当前岗位角色")
    parser.add_argument("--target", default="PAY_CORE_ROLE", help="目标岗位角色")
    parser.add_argument("--current-perms", nargs="*",
                        default=["REPO_READ", "CI_READ"],
                        help="当前持有的权限列表")
    parser.add_argument("--file", help="JSON 输入文件 (覆盖其他参数)")
    parser.add_argument("--json", action="store_true", help="输出纯 JSON")
    parser.add_argument("--list-roles", action="store_true", help="列出所有已知角色")

    args = parser.parse_args()

    if args.list_roles:
        if _HAS_CONTEXT:
            roles = get_all_roles()
            for name, info in roles.items():
                print(f"{name}: {info.get('title','')} → {info.get('permissions',[])}")
        else:
            for name, perms in ROLES_PERMISSIONS.items():
                print(f"{name}: {perms}")
        return

    if args.file:
        with open(args.file, "r", encoding="utf-8") as f:
            data = json.load(f)
        current_perms = data.get("current_permissions", [])
        target_role = data.get("target_role", "PAY_CORE_ROLE")
        current_role = data.get("current_role", "unknown")
        subject = data.get("subject", "unknown")

        if _HAS_CONTEXT and "employee" in data:
            ctx = build_context(data["employee"], target_role=target_role)
            result = compute_delta_from_context(ctx)
        else:
            result = compute_delta(current_perms, target_role, current_role)
            result["subject"] = subject
    else:
        current_perms = args.current_perms
        target_role = args.target
        current_role = args.current_role
        subject = args.subject

        if _HAS_CONTEXT:
            emp = {
                "id": subject,
                "name": subject,
                "department": "RND",
                "sub_group": "RND-A",
                "rank": "P7",
                "role": current_role,
                "permissions": current_perms,
            }
            ctx = build_context(emp, target_role=target_role)
            result = compute_delta_from_context(ctx)
        else:
            result = compute_delta(current_perms, target_role, current_role)
            result["subject"] = subject

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"\n{'='*60}")
        print(f"  PermiNexus 权限差集计算")
        print(f"{'='*60}")
        print(f"  Subject:      {result['subject']}")
        print(f"  Current Role: {result['current_role']}")
        print(f"  Target Role:  {result['target_role']}")
        print(f"{'='*60}\n")
        print(format_delta_table(result["delta"]))
        stats = summary_stats(result["delta"])
        print(f"\n{'='*60}")
        print(f"  Summary: ADD={stats['ADD']} KEEP={stats['KEEP']} "
              f"DEMOTE={stats['DEMOTE']} REMOVE={stats['REMOVE']}")
        print(f"{'='*60}\n")


if __name__ == "__main__":
    main()
