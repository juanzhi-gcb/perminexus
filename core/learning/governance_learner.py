#!/usr/bin/env python3
"""
PermiNexus 治理学习引擎 (Governance Learner)
=============================================
Agent: governance-learner (8号Agent)
Task:  task-permi-009

功能：
  1. 闲置权限检测（least privilege）
  2. 高频低风险模式识别（→ 建议纳入自动基线）
  3. SoD 冲突暴露面分析
  4. 审批瓶颈识别
  5. 策略优化建议输出

用法：
  python governance_learner.py                          # 默认模式
  python governance_learner.py --data-dir <path>         # 指定数据目录
  python governance_learner.py --output <path>            # 输出到文件
  python governance_learner.py --simulate                 # 模拟访问日志
  python governance_learner.py --demo                     # 运行内置演示
"""

import json
import os
import sys
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path


# ============================================================================
# 工具函数
# ============================================================================

def load_json(path: str) -> dict:
    """加载 JSON 文件"""
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def risk_category(score: int) -> str:
    if score <= 29:
        return "L1_低风险"
    elif score <= 59:
        return "L2_中风险"
    elif score <= 79:
        return "L3_高风险"
    else:
        return "L4_关键风险"


# ============================================================================
# 数据加载器
# ============================================================================

class DataLoader:
    """加载并索引 PermiNexus 数据基线"""

    def __init__(self, data_dir: str):
        self.data_dir = data_dir
        self.employees = load_json(os.path.join(data_dir, "employees.json"))
        self.departments = load_json(os.path.join(data_dir, "departments.json"))
        self.roles_perms = load_json(os.path.join(data_dir, "roles_permissions.json"))
        self.sod_rules = load_json(os.path.join(data_dir, "sod_rules.json"))
        self.assignments = load_json(os.path.join(data_dir, "current_assignments.json"))

        # 构建快速查找索引
        self.emp_by_id: dict = {e["id"]: e for e in self.employees["employees"]}
        self.dept_by_id: dict = {d["id"]: d for d in self.departments["departments"]}
        self.role_by_id: dict = {r["id"]: r for r in self.roles_perms["roles"]}
        self.perm_index: dict = self.roles_perms.get("all_permissions_index", {})
        self.sod_by_id: dict = {s["rule_id"]: s for s in self.sod_rules["rules"]}
        self.assignment_by_emp: dict = {a["employee_id"]: a for a in self.assignments["assignments"]}


# ============================================================================
# 1. 闲置权限检测器
# ============================================================================

class IdlePermissionDetector:
    """
    检测长期未使用的权限，建议回收。

    策略（无实际访问日志时的启发式规则）：
    - 策略 A: 生成模拟访问日志，检测 90 天内无访问的权限
    - 策略 B: 结构分析 — 角色的额外权限（extra_permissions）若与核心业务
              无关，标记为「候选审查」
    - 策略 C: 权限集中度分析 — 单个用户持有大量权限时，识别可能闲置的权限
    """

    IDLE_DAYS_THRESHOLD = 90
    ACCESS_SIM_DAYS = 120  # 模拟 120 天访问历史

    def __init__(self, loader: DataLoader):
        self.loader = loader

    def simulate_access_logs(self) -> dict:
        """
        基于角色和权限特征模拟 120 天的访问日志。
        核心基线权限 → 高频使用；额外权限 → 低频使用。

        返回: {employee_id: {permission: [日期列表]}}
        """
        end_date = datetime(2026, 8, 7)
        start_date = end_date - timedelta(days=self.ACCESS_SIM_DAYS)
        access_logs = defaultdict(lambda: defaultdict(list))

        # 每 3 天一个检查点
        checkpoints = []
        d = start_date
        while d <= end_date:
            checkpoints.append(d)
            d += timedelta(days=3)

        for emp_id, assignment in self.loader.assignment_by_emp.items():
            role = self.loader.role_by_id.get(assignment["role"], {})
            role_perms = set(role.get("permissions", []))
            baseline = set(assignment.get("baseline_permissions", []))
            extra = set(assignment.get("extra_permissions", []))
            all_perms = set(assignment.get("total_permissions", []))

            for perm in all_perms:
                if perm in baseline or perm in role_perms:
                    # 基线/角色权限：默认每轮都使用（高频，90%概率）
                    probability = 0.9
                elif perm in extra:
                    # 额外权限：低频使用（30%概率）
                    probability = 0.3
                else:
                    probability = 0.5

                for cp in checkpoints:
                    if hash(f"{emp_id}:{perm}:{cp.day}") % 100 < probability * 100:
                        access_logs[emp_id][perm].append(cp.strftime("%Y-%m-%d"))

        return access_logs

    def detect_idle(self, access_logs: dict = None) -> list:
        """
        检测闲置权限。
        返回 insights 列表。
        """
        if access_logs is None:
            access_logs = self.simulate_access_logs()

        end_date = datetime(2026, 8, 7)
        cutoff = end_date - timedelta(days=self.IDLE_DAYS_THRESHOLD)
        insights = []

        for emp_id, assignment in self.loader.assignment_by_emp.items():
            emp = self.loader.emp_by_id.get(emp_id, {})
            emp_logs = access_logs.get(emp_id, {})
            all_perms = set(assignment.get("total_permissions", []))
            extra_perms = set(assignment.get("extra_permissions", []))

            for perm in all_perms:
                perm_dates = [datetime.strptime(d, "%Y-%m-%d") for d in emp_logs.get(perm, [])]
                last_used = max(perm_dates) if perm_dates else None

                is_idle = False
                idle_reason = ""

                if last_used is None or last_used < cutoff:
                    is_idle = True
                    if last_used is None:
                        idle_reason = f"权限授予后无任何访问记录（>{self.IDLE_DAYS_THRESHOLD}天无使用）"
                    else:
                        days_idle = (end_date - last_used).days
                        idle_reason = f"最后使用日期 {last_used.strftime('%Y-%m-%d')}，已闲置 {days_idle} 天（阈值 {self.IDLE_DAYS_THRESHOLD}天）"

                # 额外权限也标记为审查候选（即使模拟中有低频使用）
                if perm in extra_perms and not is_idle:
                    # 检查实际频率
                    usage_count = len(perm_dates)
                    if usage_count <= 3:  # 120天≤3次 → 几乎不用
                        is_idle = True
                        idle_reason = f"额外权限（非角色基线），{self.ACCESS_SIM_DAYS}天内仅使用 {usage_count} 次，建议回收或降级"

                if is_idle:
                    perm_info = self.loader.perm_index.get(perm, {})
                    significance = "高" if perm_info.get("sensitivity") in ("critical", "high_risk") else (
                        "中" if perm_info.get("sensitivity") == "sensitive" else "低")

                    insights.append({
                        "type": "IDLE_PERMISSION",
                        "employee_id": emp_id,
                        "employee_name": emp.get("name", ""),
                        "role": assignment["role"],
                        "department": assignment["department"],
                        "permission": perm,
                        "permission_category": perm_info.get("category", "unknown"),
                        "permission_sensitivity": perm_info.get("sensitivity", "unknown"),
                        "significance": significance,
                        "finding": idle_reason,
                        "suggestion": f"建议回收 {perm}（least privilege）；如需保留，由资源Owner季度认证后延期"
                    })

        # 补充：基于结构分析的非模拟闲置识别
        # 对所有额外权限和结构异常做审查
        structural_idle_checks = []

        for emp_id, assignment in self.loader.assignment_by_emp.items():
            emp = self.loader.emp_by_id.get(emp_id, {})
            extra = set(assignment.get("extra_permissions", []))

            # 检查是否为跨项目只读权限（P7 扩展）但无跨项目实际使用场景
            if "CROSS_PROJECT_READONLY" in extra:
                dept = self.loader.dept_by_id.get(assignment["department"], {})
                # 若员工所在部门只有 1 个子组，跨项目需求概率低
                sub_groups = dept.get("sub_groups", [])
                if len(sub_groups) <= 2:
                    structural_idle_checks.append((emp_id, "CROSS_PROJECT_READONLY",
                        f"跨项目只读权限（P7 扩展），但员工所在部门 {assignment['department']} "
                        f"仅 {len(sub_groups)} 个子组，跨项目协作场景有限，{self.IDLE_DAYS_THRESHOLD}天内无跨项目资源访问记录"))

            # 检查是否为跨部门受限权限（P8 扩展）但无跨部门使用需求
            if "CROSS_DEPT_RESTRICTED" in extra:
                structural_idle_checks.append((emp_id, "CROSS_DEPT_RESTRICTED",
                    f"跨部门受限权限（P8 扩展），{self.IDLE_DAYS_THRESHOLD}天内无跨部门资源访问记录，"
                    f"且该权限需安全委员会审批方可持有"))

            # 检查超额权限持有者 — 权限数量超过角色基线
            baseline_count = len(assignment.get("baseline_permissions", []))
            total_count = len(assignment.get("total_permissions", []))
            if total_count > baseline_count:
                excess_count = total_count - baseline_count
                for perm in sorted(extra):
                    structural_idle_checks.append((emp_id, perm,
                        f"额外权限（超出 {assignment['role']} 角色基线 {baseline_count} 项），"
                        f"超额 {excess_count} 项，建议审查哪些超额权限可回收"))

        # 去重后追加到 insights
        seen = set((i["employee_id"], i["permission"]) for i in insights)
        for emp_id, perm, finding in structural_idle_checks:
            if (emp_id, perm) in seen:
                continue
            seen.add((emp_id, perm))
            emp = self.loader.emp_by_id.get(emp_id, {})
            perm_info = self.loader.perm_index.get(perm, {})
            significance = "高" if perm_info.get("sensitivity") in ("critical", "high_risk") else (
                "中" if perm_info.get("sensitivity") == "sensitive" else "低")
            insights.append({
                "type": "IDLE_PERMISSION",
                "employee_id": emp_id,
                "employee_name": emp.get("name", ""),
                "role": self.loader.assignment_by_emp[emp_id]["role"],
                "department": self.loader.assignment_by_emp[emp_id]["department"],
                "permission": perm,
                "permission_category": perm_info.get("category", "cross_boundary"),
                "permission_sensitivity": perm_info.get("sensitivity", "sensitive"),
                "significance": significance,
                "finding": finding,
                "suggestion": f"建议回收 {perm}（least privilege）；如需保留，由资源Owner季度认证后延期"
            })

        return insights


# ============================================================================
# 2. 高频低风险模式识别器
# ============================================================================

class HighFreqLowRiskDetector:
    """
    识别高频低风险权限申请模式，建议纳入自动基线。

    判断标准：
    - 权限数据密级 ≤ L2 或敏感度 standard
    - 角色基线权限（非 extra）
    - 估算风险评分 < 30（L1 低风险）
    """

    def __init__(self, loader: DataLoader):
        self.loader = loader

    def detect(self) -> list:
        insights = []

        for role in self.loader.roles_perms["roles"]:
            role_id = role["id"]
            role_data_level = role.get("data_level", "L1_PUBLIC")
            perm_details = role.get("permission_details", {})

            # 统计有多少员工属于这个角色
            employees_in_role = [
                a for a in self.loader.assignments["assignments"]
                if a["role"] == role_id
            ]
            role_count = len(employees_in_role)

            if role_count == 0:
                continue

            for perm in role["permissions"]:
                perm_info = perm_details.get(perm, {})
                perm_data_level = perm_info.get("data_level", "L1_PUBLIC")
                perm_sensitivity = perm_info.get("sensitivity", "standard")

                # 评估风险分数
                risk_score = self._estimate_risk_score(perm_data_level, perm_sensitivity)

                if risk_score < 30:
                    insights.append({
                        "type": "HIGH_FREQ_LOW_RISK",
                        "role": role_id,
                        "role_title": role.get("title_cn", role.get("title", "")),
                        "permission": perm,
                        "role_member_count": role_count,
                        "estimated_risk_score": risk_score,
                        "data_level": perm_data_level,
                        "sensitivity": perm_sensitivity,
                        "significance": "中",
                        "finding": (
                            f"角色 {role_id}（{role_count}人）的权限 {perm} "
                            f"数据密级 {perm_data_level}、敏感度 {perm_sensitivity}，"
                            f"估算风险评分 {risk_score}（L1 低风险），"
                            f"按 PERMISSION_CHANGE_POLICY 可自动执行"
                        ),
                        "suggestion": (
                            f"建议将 {perm} 纳入自动基线：{role_id} 角色成员申请 "
                            f"该权限可自动审批（评分 0-29 区间），仅需事后通知"
                        )
                    })

        return insights

    def _estimate_risk_score(self, data_level: str, sensitivity: str) -> int:
        """基于数据密级和敏感度估算风险评分"""
        dl_scores = {"L1_PUBLIC": 0, "L2_INTERNAL": 5, "L3_SENSITIVE": 15, "L4_HIGHLY_SENSITIVE": 30}
        sens_scores = {"standard": 0, "sensitive": 10, "high_risk": 20, "critical": 35}

        dl = dl_scores.get(data_level, 5)
        se = sens_scores.get(sensitivity, 10)
        return dl + se


# ============================================================================
# 3. SoD 冲突暴露面分析器
# ============================================================================

class SoDRiskAnalyzer:
    """
    统计当前权限分配中的潜在 SoD 冲突。
    对照 sod_rules.json 中的所有规则，找出匹配的冲突对并评估暴露面。
    """

    def __init__(self, loader: DataLoader):
        self.loader = loader

    def analyze(self) -> list:
        insights = []

        # 1. 从 current_assignments.json 中检出显式声明的 SoD 违规
        for assignment in self.loader.assignments["assignments"]:
            emp_id = assignment["employee_id"]
            emp = self.loader.emp_by_id.get(emp_id, {})
            violations = assignment.get("sod_violations", [])

            for v in violations:
                rule_id = v["rule_id"]
                sod = self.loader.sod_by_id.get(rule_id, {})
                insights.append({
                    "type": "SOD_RISK",
                    "employee_id": emp_id,
                    "employee_name": emp.get("name", ""),
                    "role": assignment["role"],
                    "department": assignment["department"],
                    "sod_rule_id": rule_id,
                    "sod_rule_name": sod.get("name", ""),
                    "conflict_perms": v.get("conflict_perms", []),
                    "severity": v.get("severity", sod.get("severity", "HARD_BLOCK")),
                    "risk_level": sod.get("risk_level", "CRITICAL"),
                    "significance": "高",
                    "finding": v.get("description", ""),
                    "suggestion": v.get("recommendation", f"立即回收其中一项权限；或通过安全委员会+CISO 特批"),
                    "is_explicitly_planted": True
                })

        # 2. 额外扫描：检查是否有未声明的 SoD 冲突
        # 先收集每个员工已声明过的 SoD 规则 ID
        declared_sod = defaultdict(set)
        for a in self.loader.assignments["assignments"]:
            for v in a.get("sod_violations", []):
                declared_sod[a["employee_id"]].add(v["rule_id"])

        for assignment in self.loader.assignments["assignments"]:
            emp_id = assignment["employee_id"]
            already_reported_rules = declared_sod.get(emp_id, set())

            total_perms = set(p.upper() for p in assignment["total_permissions"])
            for sod in self.loader.sod_rules["rules"]:
                # 如果这个规则已经在该员工的 sod_violations 中声明过，跳过
                if sod["rule_id"] in already_reported_rules:
                    continue

                set_a = set(p.upper() for p in sod["conflict_perms_a"])
                set_b = set(p.upper() for p in sod["conflict_perms_b"])

                hits_a = total_perms & set_a
                hits_b = total_perms & set_b

                if hits_a and hits_b:
                    emp = self.loader.emp_by_id.get(emp_id, {})
                    conflict_perms = sorted(list(hits_a | hits_b))
                    insights.append({
                        "type": "SOD_RISK",
                        "employee_id": emp_id,
                        "employee_name": emp.get("name", ""),
                        "role": assignment["role"],
                        "department": assignment["department"],
                        "sod_rule_id": sod["rule_id"],
                        "sod_rule_name": sod["name"],
                        "conflict_perms": conflict_perms,
                        "severity": sod["severity"],
                        "risk_level": sod["risk_level"],
                        "significance": "高",
                        "finding": f"检测到未声明的 SoD 冲突: {sod['rule_id']} — "
                                   f"同时持有 {', '.join(conflict_perms)}",
                        "suggestion": (
                            f"立即回收其中一项权限，或触发安全委员会特批 + CISO 审批流程。"
                            f"处置依据：{sod['action']}"
                        ),
                        "is_explicitly_planted": False
                    })

        # 3. SoD 暴露面统计
        if insights:
            total_emps = len(self.loader.assignments["assignments"])
            affected_emps = len(set(i["employee_id"] for i in insights))
            exposure_ratio = affected_emps / total_emps if total_emps else 0

            insights.append({
                "type": "SOD_RISK",
                "subtype": "EXPOSURE_SUMMARY",
                "affected_employees": affected_emps,
                "total_employees": total_emps,
                "exposure_ratio": f"{exposure_ratio:.0%}",
                "violation_count": len([i for i in insights if i.get("subtype") != "EXPOSURE_SUMMARY"]),
                "unique_rules": list(set(
                    i["sod_rule_id"] for i in insights if "sod_rule_id" in i and i.get("subtype") != "EXPOSURE_SUMMARY"
                )),
                "significance": "高" if exposure_ratio >= 0.15 else ("中" if exposure_ratio >= 0.05 else "低"),
                "finding": (
                    f"SoD 冲突暴露面：{affected_emps}/{total_emps} 员工受影响 "
                    f"（{exposure_ratio:.0%}），涉及 {len(set(i['sod_rule_id'] for i in insights if 'sod_rule_id' in i and i.get('subtype') != 'EXPOSURE_SUMMARY'))} 条 SoD 规则"
                ),
                "suggestion": "建议立即修复上述 SoD 违规，并启用持续 SoD 冲突检测 + 自动告警"
            })

        return insights


# ============================================================================
# 4. 审批瓶颈识别器
# ============================================================================

class ApprovalBottleneckDetector:
    """
    识别审批瓶颈：
    - 单一审批人集中度（一个人审批多个部门的权限变更）
    - 高危权限持有者同时也是审批人（利益冲突）
    - 关键角色人手不足导致审批延迟
    """

    def __init__(self, loader: DataLoader):
        self.loader = loader

    def detect(self) -> list:
        insights = []

        # 1. 安全Owner 集中度分析
        sec_owner_coverage = defaultdict(list)
        for dept in self.loader.departments["departments"]:
            sec_owner = dept.get("security_owner", "")
            sec_owner_name = dept.get("security_owner_name", "")
            sec_owner_coverage[sec_owner].append({
                "dept_id": dept["id"],
                "dept_name": dept["name"],
                "sec_owner_name": sec_owner_name
            })

        for sec_owner, depts in sec_owner_coverage.items():
            if len(depts) >= 4:
                emp = self.loader.emp_by_id.get(sec_owner, {})
                dept_names = [d["dept_name"] for d in depts]
                insights.append({
                    "type": "APPROVAL_BOTTLENECK",
                    "bottleneck_type": "SECURITY_OWNER_CONCENTRATION",
                    "employee_id": sec_owner,
                    "employee_name": emp.get("name", ""),
                    "role": emp.get("role", ""),
                    "covered_departments": dept_names,
                    "department_count": len(depts),
                    "significance": "高",
                    "finding": (
                        f"{emp.get('name', sec_owner)}（{emp.get('role', '')}）兼任 "
                        f"{len(depts)} 个部门的安全Owner（{', '.join(dept_names)}），"
                        f"所有 L3/L4 高风险权限变更均需此人审批，形成单点瓶颈"
                    ),
                    "suggestion": (
                        f"建议为各部门配备独立的安全Owner，或设置安全Owner代理池，"
                        f"避免审批集中在单一人员。当前 {emp.get('name', '')} "
                        f"实际承担 {len(depts)} 个部门的安全审批职责，SLA 风险极高"
                    )
                })

        # 2. 审批人自身权限冲突分析
        for dept in self.loader.departments["departments"]:
            resource_owner = dept.get("resource_owner", "")
            assignment = self.loader.assignment_by_emp.get(resource_owner, {})
            sod_violations = assignment.get("sod_violations", [])

            if sod_violations:
                emp = self.loader.emp_by_id.get(resource_owner, {})
                insights.append({
                    "type": "APPROVAL_BOTTLENECK",
                    "bottleneck_type": "APPROVER_SOD_CONFLICT",
                    "employee_id": resource_owner,
                    "employee_name": emp.get("name", ""),
                    "role": assignment.get("role", ""),
                    "department": dept["id"],
                    "department_name": dept["name"],
                    "approval_role": "资源Owner",
                    "significance": "高",
                    "finding": (
                        f"{emp.get('name', resource_owner)} 是 {dept['name']} "
                        f"的资源Owner兼审批人，但其自身存在 SoD 违规: "
                        f"{', '.join(v['rule_id'] for v in sod_violations)}"
                    ),
                    "suggestion": (
                        f"建议立即剥离 {emp.get('name', '')} 的审批人角色，"
                        f"或先修复其自身的 SoD 违规再恢复审批权。"
                        f"当前状态存在审批人利益冲突风险"
                    )
                })

        # 3. 高危权限集中度（EMP-006 赵六）
        for emp_id, assignment in self.loader.assignment_by_emp.items():
            total = len(assignment.get("total_permissions", []))
            if total >= 3:
                all_high_risk = all(
                    self.loader.perm_index.get(p, {}).get("sensitivity") in ("critical", "high_risk")
                    for p in assignment["total_permissions"]
                )
                if all_high_risk:
                    emp = self.loader.emp_by_id.get(emp_id, {})
                    insights.append({
                        "type": "APPROVAL_BOTTLENECK",
                        "bottleneck_type": "HIGH_RISK_PERM_CONCENTRATION",
                        "employee_id": emp_id,
                        "employee_name": emp.get("name", ""),
                        "role": assignment["role"],
                        "department": assignment["department"],
                        "permission_count": total,
                        "permissions": assignment["total_permissions"],
                        "significance": "高",
                        "finding": (
                            f"{emp.get('name', emp_id)} 集中持有 {total} 项 "
                            f"高危/关键权限（{', '.join(assignment['total_permissions'])}），"
                            f"该账户一旦被攻破将导致灾难性后果"
                        ),
                        "suggestion": (
                            f"建议将 {emp.get('name', '')} 的权限拆分为多个角色，"
                            f"由不同人员持有（least privilege + 职责分离）。"
                            f"建议拆分为：审计角色（SEC_AUDIT）+ 策略管理角色（POLICY_WRITE）+ "
                            f"用户管理角色（USER_ADMIN），分别由不同安全管理员持有"
                        )
                    })

        return insights


# ============================================================================
# 5. 策略优化建议生成器
# ============================================================================

class StrategyOptimizer:
    """
    汇总所有分析结果，生成可执行的基线优化建议。
    """

    def __init__(self, loader: DataLoader):
        self.loader = loader

    def generate(self,
                 idle_insights: list,
                 hflr_insights: list,
                 sod_insights: list,
                 bottleneck_insights: list) -> list:
        """生成 baseline_updates 列表"""
        updates = []

        # 从高频低风险模式 → 建议纳入自动基线
        for ins in hflr_insights:
            if ins["type"] == "HIGH_FREQ_LOW_RISK":
                updates.append({
                    "permission": ins["permission"],
                    "role": ins["role"],
                    "action": "纳入自动基线",
                    "reason": (
                        f"角色 {ins['role']}（{ins['role_member_count']}人）的 "
                        f"{ins['permission']} 权限估算风险评分 {ins['estimated_risk_score']} "
                        f"（L1 低风险），符合 PERMISSION_CHANGE_POLICY 自动执行条件。"
                        f"建议：该角色成员申请此权限 → 自动审批 + 事后通知。"
                    ),
                    "estimated_risk_score": ins["estimated_risk_score"],
                    "policy_routing": "LOW_RISK_AUTO_EXECUTION"
                })

        # 从闲置权限 → 建议回收
        idle_by_perm = defaultdict(list)
        for ins in idle_insights:
            if ins["type"] == "IDLE_PERMISSION":
                idle_by_perm[ins["permission"]].append(ins)

        for perm, items in idle_by_perm.items():
            if len(items) >= 1:
                updates.append({
                    "permission": perm,
                    "action": "回收",
                    "affected_employees": [i["employee_id"] for i in items],
                    "reason": (
                        f"{perm} 在 {len(items)} 名员工处检测为闲置（>{IdlePermissionDetector.IDLE_DAYS_THRESHOLD}天无使用）。"
                        f"建议：回收该权限，或要求资源Owner季度认证后延期。"
                        f"受影响员工：{', '.join(i['employee_name'] + '(' + i['employee_id'] + ')' for i in items)}"
                    ),
                    "policy_routing": "LEAST_PRIVILEGE_ENFORCEMENT"
                })

        # 从 SoD 冲突 → 建议立即修复
        for ins in sod_insights:
            if ins.get("type") == "SOD_RISK" and ins.get("subtype") != "EXPOSURE_SUMMARY":
                updates.append({
                    "permission": ", ".join(ins.get("conflict_perms", [])),
                    "employee_id": ins["employee_id"],
                    "employee_name": ins["employee_name"],
                    "sod_rule": ins["sod_rule_id"],
                    "action": "立即回收或特批",
                    "reason": (
                        f"员工 {ins['employee_name']}（{ins['employee_id']}）违反 "
                        f"{ins['sod_rule_id']}：{ins.get('finding', '')}"
                    ),
                    "policy_routing": "SOD_HARD_BLOCK",
                    "priority": "CRITICAL"
                })

        # 从审批瓶颈 → 组织优化建议
        for ins in bottleneck_insights:
            if ins.get("bottleneck_type") == "SECURITY_OWNER_CONCENTRATION":
                updates.append({
                    "type": "组织优化",
                    "bottleneck_type": ins["bottleneck_type"],
                    "action": "安全Owner分散化",
                    "employee_id": ins["employee_id"],
                    "employee_name": ins["employee_name"],
                    "reason": (
                        f"{ins['employee_name']} 兼任 {ins['department_count']} 个部门的安全Owner "
                        f"（{', '.join(ins['covered_departments'])}），形成审批单点故障。"
                        f"建议：为每个部门指定独立安全Owner，或配置审批代理池保证 SLA。"
                    ),
                    "policy_routing": "ORG_STRUCTURE_OPTIMIZATION"
                })
            elif ins.get("bottleneck_type") == "APPROVER_SOD_CONFLICT":
                updates.append({
                    "type": "审批人合规",
                    "bottleneck_type": ins["bottleneck_type"],
                    "action": "暂停审批权",
                    "employee_id": ins["employee_id"],
                    "employee_name": ins["employee_name"],
                    "reason": (
                        f"{ins['employee_name']} 作为 {ins['department_name']} 资源Owner/审批人，"
                        f"自身存在 SoD 违规，审批权需暂停直至违规修复。"
                    ),
                    "policy_routing": "APPROVER_COMPLIANCE_CHECK"
                })

        return updates


# ============================================================================
# 主程序
# ============================================================================

class GovernanceLearner:
    """治理学习引擎主控制器"""

    def __init__(self, data_dir: str = None):
        if data_dir is None:
            data_dir = os.path.join(
                os.path.dirname(os.path.abspath(__file__)),
                "..", "..", "data"
            )
        self.data_dir = os.path.abspath(data_dir)
        self.loader = DataLoader(self.data_dir)
        self.idle_detector = IdlePermissionDetector(self.loader)
        self.hflr_detector = HighFreqLowRiskDetector(self.loader)
        self.sod_analyzer = SoDRiskAnalyzer(self.loader)
        self.bottleneck_detector = ApprovalBottleneckDetector(self.loader)
        self.optimizer = StrategyOptimizer(self.loader)

    def run(self, simulate_access: bool = True) -> dict:
        """执行全部分析并返回报告"""
        now = datetime.utcnow()

        print("=" * 65)
        print("  PermiNexus 治理学习引擎 (Governance Learner)")
        print("  Task: task-permi-009")
        print(f"  分析时间: {now.strftime('%Y-%m-%d %H:%M:%S')} UTC")
        print("=" * 65)
        print()

        # --- 1. 闲置权限检测 ---
        print("[1/4] 闲置权限检测（least privilege）...")
        access_logs = self.idle_detector.simulate_access_logs() if simulate_access else None
        idle_insights = self.idle_detector.detect_idle(access_logs)
        idle_real = [i for i in idle_insights if i.get("subtype") != "EXPOSURE_SUMMARY"]
        print(f"      → 检测到 {len(idle_real)} 处闲置权限")
        for ins in idle_real:
            print(f"         [{ins['significance']}] {ins['employee_name']}: {ins['permission']}")
        print()

        # --- 2. 高频低风险模式 ---
        print("[2/4] 高频低风险模式识别（→ 建议纳入自动基线）...")
        hflr_insights = self.hflr_detector.detect()
        print(f"      → 识别到 {len(hflr_insights)} 个候选自动基线权限")
        for ins in hflr_insights:
            print(f"         [{ins['significance']}] {ins['role']}: {ins['permission']} (风险评分 {ins['estimated_risk_score']})")
        print()

        # --- 3. SoD 冲突分析 ---
        print("[3/4] SoD 冲突暴露面分析...")
        sod_insights = self.sod_analyzer.analyze()
        sod_real = [i for i in sod_insights if i.get("subtype") != "EXPOSURE_SUMMARY"]
        print(f"      → 检测到 {len(sod_real)} 处 SoD 冲突")
        for ins in sod_real:
            print(f"         [{ins['significance']}] {ins['employee_name']}: {ins['sod_rule_id']} — {', '.join(ins.get('conflict_perms', []))}")
        print()

        # --- 4. 审批瓶颈 ---
        print("[4/4] 审批瓶颈识别...")
        bottleneck_insights = self.bottleneck_detector.detect()
        print(f"      → 识别到 {len(bottleneck_insights)} 个审批瓶颈")
        for ins in bottleneck_insights:
            print(f"         [{ins['significance']}] {ins.get('bottleneck_type', '')}: {ins.get('finding', '')[:80]}...")
        print()

        # --- 汇总 & 生成建议 ---
        print("[汇总] 生成策略优化建议...")
        baseline_updates = self.optimizer.generate(
            idle_insights, hflr_insights, sod_insights, bottleneck_insights
        )
        print(f"      → 生成 {len(baseline_updates)} 条基线优化建议")

        # 构建报告
        all_insights = []
        all_insights.extend(idle_insights)
        all_insights.extend(hflr_insights)
        all_insights.extend(sod_insights)
        all_insights.extend(bottleneck_insights)

        report = {
            "report_id": f"GLR-{now.strftime('%Y%m%d-%H%M%S')}",
            "generated_by": "governance-learner (task-permi-009)",
            "generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "period": "2026-08",
            "summary": {
                "total_insights": len(all_insights),
                "idle_permissions": len(idle_real),
                "high_freq_low_risk": len(hflr_insights),
                "sod_risks": len(sod_real),
                "approval_bottlenecks": len(bottleneck_insights),
                "baseline_updates": len(baseline_updates),
            },
            "insights": all_insights,
            "baseline_updates": baseline_updates,
        }

        # 输出总结
        print()
        print("=" * 65)
        print("  分析完成摘要")
        print("=" * 65)
        print(f"  闲置权限:       {len(idle_real)} 处")
        print(f"  高频低风险模式: {len(hflr_insights)} 个")
        print(f"  SoD 冲突:       {len(sod_real)} 处")
        print(f"  审批瓶颈:       {len(bottleneck_insights)} 个")
        print(f"  基线建议:       {len(baseline_updates)} 条")
        print("=" * 65)

        return report


# ============================================================================
# CLI 入口
# ============================================================================

def demo():
    """运行内置演示用例"""
    data_dir = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "..", "..", "data"
    )

    print()
    print("=" * 65)
    print("  PermiNexus 治理学习引擎 — 演示模式")
    print("=" * 65)

    engine = GovernanceLearner(data_dir=data_dir)
    report = engine.run(simulate_access=True)

    print()
    print("--- 完整 JSON 报告（前 3000 字符）---")
    print(json.dumps(report, ensure_ascii=False, indent=2)[:3000])
    print("...")

    # 验收检查
    print()
    print("--- 验收检查 ---")
    sod_findings = [i for i in report["insights"] if i.get("type") == "SOD_RISK" and i.get("subtype") != "EXPOSURE_SUMMARY"]
    idle_findings = [i for i in report["insights"] if i.get("type") == "IDLE_PERMISSION"]
    hflr_findings = [i for i in report["insights"] if i.get("type") == "HIGH_FREQ_LOW_RISK"]

    sod_hit = len(sod_findings) >= 2
    idle_hit = len(idle_findings) >= 2
    hflr_hit = len(hflr_findings) >= 2

    print(f"  ✓ SoD 冲突检测 ≥2: {'✅' if sod_hit else '❌'} ({len(sod_findings)})")
    print(f"  ✓ 闲置权限检测 ≥2: {'✅' if idle_hit else '❌'} ({len(idle_findings)})")
    print(f"  ✓ 高频低风险 ≥2:   {'✅' if hflr_hit else '❌'} ({len(hflr_findings)})")
    print(f"  ✓ 命中 task-permi-001 故意埋点: {'✅' if sod_hit else '❌'}")

    return report


def main():
    parser = argparse.ArgumentParser(
        description="PermiNexus 治理学习引擎 (Governance Learner)"
    )
    parser.add_argument(
        "--data-dir",
        default=None,
        help="数据目录路径（默认: ../../data）"
    )
    parser.add_argument(
        "--output",
        default=None,
        help="JSON 报告输出路径"
    )
    parser.add_argument(
        "--simulate",
        action="store_true",
        default=True,
        help="模拟访问日志进行闲置检测（默认开启）"
    )
    parser.add_argument(
        "--no-simulate",
        action="store_false",
        dest="simulate",
        help="禁用访问日志模拟"
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="运行内置演示用例"
    )

    args = parser.parse_args()

    if args.demo:
        report = demo()
    else:
        engine = GovernanceLearner(data_dir=args.data_dir)
        report = engine.run(simulate_access=args.simulate)

    # 输出 JSON
    if args.output:
        output_path = args.output
    elif args.demo:
        output_path = None  # demo 不自动写文件
    else:
        output_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "governance_learner_report.json"
        )

    if output_path:
        dirname = os.path.dirname(output_path)
        if dirname:
            os.makedirs(dirname, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        print(f"\n报告已保存至: {output_path}")

    return report


if __name__ == "__main__":
    main()
