#!/usr/bin/env python3
"""
Identity Context Builder — PermiNexus 身份上下文构建器

基于企业岗位-角色-权限基线，为给定员工构建完整身份上下文：
  - 部门/岗位 → 应有角色
  - 角色基线权限集合
  - 数据密级要求 (L1-L4)
  - 特殊约束标记 (如薪酬岗位 SoD 检查)

数据来源：
  1. 外部 JSON 文件 (shared/projects/proj-perminexus/data/)
  2. 内置基线 (从制度知识图谱 + policy_docs 提取)
"""

import json
import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional


# ============================================================
#  内置基线数据 — 与 GraphRAG 制度图谱 / policy_docs.md 对齐
# ============================================================

ROLES_PERMISSIONS = {
    "BI_ROLE": {
        "title": "数据分析师",
        "permissions": ["BI_ANALYST", "DASHBOARD_READONLY"],
        "data_level": "L2_INTERNAL",
        "description": "数据分析与看板只读",
    },
    "FIN_ROLE": {
        "title": "财务专员",
        "permissions": ["FINANCE_READ", "INVOICE_CREATE"],
        "data_level": "L3_SENSITIVE",
        "description": "财务数据读取与发票创建",
    },
    "DEV_ROLE": {
        "title": "研发工程师",
        "permissions": ["REPO_READ", "CI_READ"],
        "data_level": "L2_INTERNAL",
        "description": "代码仓库读取与 CI 读取",
    },
    "PAY_CORE_ROLE": {
        "title": "支付核心工程师",
        "permissions": ["PAY_WRITE", "LEDGER_WRITE", "PROD_ADMIN"],
        "data_level": "L4_HIGHLY_SENSITIVE",
        "description": "支付系统写入、账本写入、生产管理",
    },
    "SEC_ROLE": {
        "title": "安全管理员",
        "permissions": ["SEC_AUDIT", "POLICY_WRITE", "USER_ADMIN"],
        "data_level": "L4_HIGHLY_SENSITIVE",
        "description": "安全审计、策略编写、用户管理",
    },
    "SALARY_ROLE": {
        "title": "薪酬专员",
        "permissions": ["SALARY_READ", "HRADMIN_BASIC"],
        "data_level": "L3_SENSITIVE",
        "description": "薪酬数据读取与基础 HR 管理",
        "sod_check": True,  # 薪酬岗位需 SoD 检查
    },
}

DATA_LEVELS = {
    "L1_PUBLIC": {"rank": 1, "description": "可任意访问"},
    "L2_INTERNAL": {"rank": 2, "description": "需入职基线，离职即回收"},
    "L3_SENSITIVE": {"rank": 3, "description": "需数据 Owner 审批，季度认证"},
    "L4_HIGHLY_SENSITIVE": {"rank": 4, "description": "需安全委员会审批 + 强认证 (TOTP/生物识别)"},
}

DEPARTMENTS = {
    "RND": {"name": "研发部", "sub_groups": ["RND-A", "RND-B"]},
    "FIN": {"name": "财务部", "sub_groups": ["FIN-GENERAL", "FIN-PAY"]},
    "SEC": {"name": "安全部", "sub_groups": ["SEC-OPS"]},
    "HR":  {"name": "人事部", "sub_groups": ["HR-GENERAL", "HR-SALARY"]},
    "BI":  {"name": "数据分析部", "sub_groups": ["BI-REPORT"]},
}

# 职级 → 额外权限扩展规则
RANK_PRIVILEGE_RULES = {
    "P6": {"max_role": "standard", "extensions": []},
    "P7": {"max_role": "standard", "extensions": ["cross_project_readonly"]},
    "P8": {"max_role": "restricted",  "extensions": ["cross_dept_restricted"]},
}

# SoD 硬性禁配规则
SOD_RULES = [
    {
        "id": "SOD-01",
        "conflict": ["MODIFY_SUPPLIER_BANK_ACCOUNT", "INITIATE_PAYMENT"],
        "alt_conflict": ["MODIFY_SUPPLIER_BANK_ACCOUNT", "APPROVE_PAYMENT"],
        "severity": "hard",
        "description": "修改供应商银行账户 不可与 发起付款/审批付款 同时授予",
    },
    {
        "id": "SOD-02",
        "conflict": ["CREATE_SUPPLIER", "APPROVE_PAYMENT"],
        "severity": "hard",
        "description": "创建供应商 不可与 审批付款 同时授予",
    },
    {
        "id": "SOD-03",
        "conflict": ["PAYMENT_EXECUTE", "PAYMENT_APPROVE"],
        "severity": "hard",
        "description": "付款执行 不可与 付款审批 同时授予",
    },
    {
        "id": "SOD-04",
        "conflict": ["SALARY_DATA_READ", "SALARY_DATA_MODIFY"],
        "severity": "hard",
        "description": "薪酬数据读取 不可与 薪酬数据修改 同时授予",
    },
    {
        "id": "SOD-05",
        "conflict": ["PERMISSION_GRANT", "PERMISSION_APPROVAL"],
        "severity": "hard",
        "description": "权限授予 不可与 权限审批 同时授予",
    },
    {
        "id": "SOD-06",
        "conflict": ["PRODUCTION_DATABASE_WRITE", "PRODUCTION_DATABASE_AUDIT"],
        "severity": "hard",
        "description": "生产数据库写入 不可与 生产数据库审计 同时授予",
    },
]


# ============================================================
#  Identity Context
# ============================================================

@dataclass
class IdentityContext:
    """员工身份上下文（身份孪生画像）"""

    subject: str                     # 员工 ID
    name: str                        # 姓名
    department: str                  # 部门
    sub_group: str                   # 子组 (如 RND-A)
    rank: str                        # 职级 (如 P7)
    current_role: str                # 当前岗位角色
    current_permissions: List[str]   # 当前已有权限
    target_role: Optional[str] = None   # 目标岗位角色 (转岗场景)
    target_permissions: Optional[List[str]] = None  # 目标基线权限
    data_level: Optional[str] = None          # 数据密级
    target_data_level: Optional[str] = None   # 目标数据密级
    sod_flags: List[str] = field(default_factory=list)  # SoD 风险标记
    rank_extensions: List[str] = field(default_factory=list)  # 职级扩展权限
    supervisor: Optional[str] = None  # 直属主管
    metadata: Dict = field(default_factory=dict)

    def to_dict(self) -> Dict:
        return {
            "subject": self.subject,
            "name": self.name,
            "department": self.department,
            "sub_group": self.sub_group,
            "rank": self.rank,
            "current_role": self.current_role,
            "current_permissions": self.current_permissions,
            "target_role": self.target_role,
            "target_permissions": self.target_permissions,
            "data_level": self.data_level,
            "target_data_level": self.target_data_level,
            "sod_flags": self.sod_flags,
            "rank_extensions": self.rank_extensions,
            "supervisor": self.supervisor,
            "metadata": self.metadata,
        }


def load_external_data(data_dir: str) -> Dict:
    """尝试从外部 JSON 加载数据基线"""
    result = {}
    for fname in ["employees.json", "roles_permissions.json", "departments.json",
                  "current_assignments.json", "sod_rules.json"]:
        path = os.path.join(data_dir, fname)
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8") as f:
                result[fname] = json.load(f)
    return result


def _lookup_role_permissions(role: str) -> Optional[Dict]:
    """查角色基线"""
    return ROLES_PERMISSIONS.get(role)


def _lookup_data_level(level: str) -> Optional[Dict]:
    """查数据密级"""
    return DATA_LEVELS.get(level)


def _get_rank_extensions(rank: str) -> List[str]:
    """获取职级对应的扩展权限"""
    rule = RANK_PRIVILEGE_RULES.get(rank, {})
    return rule.get("extensions", [])


def _check_sod(permissions: List[str]) -> List[Dict]:
    """检查权限集合中是否存在 SoD 硬性冲突"""
    hits = []
    perm_set = set(permissions)
    for rule in SOD_RULES:
        conflict = set(rule["conflict"])
        if conflict.issubset(perm_set):
            hits.append(rule)
            continue
        alt = rule.get("alt_conflict")
        if alt and set(alt).issubset(perm_set):
            hits.append(rule)
    return hits


# ============================================================
#  Builder API
# ============================================================

def build_context(
    employee: Dict,
    target_role: Optional[str] = None,
    data: Optional[Dict] = None,
) -> IdentityContext:
    """
    构建员工身份上下文。

    Parameters
    ----------
    employee : dict
        员工信息，至少包含 id, name, department, sub_group, rank, role, permissions
    target_role : str, optional
        目标岗位角色 (转岗场景)
    data : dict, optional
        外部数据加载结果 (load_external_data 返回值)

    Returns
    -------
    IdentityContext
    """
    current_role = employee.get("role", "")
    current_perms = employee.get("permissions", [])

    # 如有外部数据，用外部角色基线；否则用内置
    if data and "roles_permissions.json" in data:
        ext_roles = data["roles_permissions.json"]
    else:
        ext_roles = None

    role_info = _lookup_role_permissions(current_role)
    if ext_roles and current_role in ext_roles:
        role_info = ext_roles[current_role]
    if role_info is None:
        role_info = {"permissions": [], "data_level": "L1_PUBLIC", "description": "未知角色"}

    # 目标角色基线
    target_perms = None
    target_data_level = None
    if target_role:
        target_info = _lookup_role_permissions(target_role)
        if ext_roles and target_role in ext_roles:
            target_info = ext_roles[target_role]
        if target_info:
            target_perms = target_info.get("permissions", [])
            target_data_level = target_info.get("data_level")

    # SoD 检查
    sod_hits = _check_sod(current_perms)

    ctx = IdentityContext(
        subject=employee.get("id", ""),
        name=employee.get("name", ""),
        department=employee.get("department", ""),
        sub_group=employee.get("sub_group", ""),
        rank=employee.get("rank", ""),
        current_role=current_role,
        current_permissions=current_perms,
        target_role=target_role,
        target_permissions=target_perms,
        data_level=role_info.get("data_level"),
        target_data_level=target_data_level,
        sod_flags=[s["id"] for s in sod_hits],
        rank_extensions=_get_rank_extensions(employee.get("rank", "")),
        supervisor=employee.get("supervisor"),
        metadata={
            "role_description": role_info.get("description", ""),
            "sod_details": sod_hits,
        },
    )
    return ctx


def get_role_baseline(role: str) -> Optional[Dict]:
    """快速查角色基线 (公共 API)"""
    return _lookup_role_permissions(role)


def get_all_roles() -> Dict:
    """返回所有已知角色基线"""
    return dict(ROLES_PERMISSIONS)


def get_data_levels() -> Dict:
    """返回数据密级定义"""
    return dict(DATA_LEVELS)


def get_sod_rules() -> List[Dict]:
    """返回 SoD 规则"""
    return list(SOD_RULES)


# ============================================================
#  Demo / CLI
# ============================================================

if __name__ == "__main__":
    # Demo: 构建 DEV_ROLE → PAY_CORE_ROLE 转岗场景的身份上下文
    emp = {
        "id": "EMP-1001",
        "name": "张研发",
        "department": "RND",
        "sub_group": "RND-A",
        "rank": "P7",
        "role": "DEV_ROLE",
        "permissions": ["REPO_READ", "CI_READ"],
        "supervisor": "EMP-2000",
    }
    target = "PAY_CORE_ROLE"
    ctx = build_context(emp, target_role=target)
    print(json.dumps(ctx.to_dict(), ensure_ascii=False, indent=2))
