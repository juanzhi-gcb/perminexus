#!/usr/bin/env python3
"""
PermiNexus 动态审批 DAG 编排引擎（Approval DAG Orchestrator）
============================================================
依据风险评分（来自 risk-intel）+ 组织关系，动态生成审批工作流 DAG：
  - AUTO：快车道，低风险自动通过
  - SINGLE：单点审批（主管或资源Owner任一）
  - PARALLEL：资源Owner + 安全Owner 并行审批
  - MULTI_APPROVAL_BLOCK：多方审批 + TOTP + JIT（SOC+CISO 双重批准或直接阻断）

用法:
    python approval_dag.py '<JSON_INPUT>'
    python approval_dag.py --file input.json
    python approval_dag.py --demo
"""

import json
import sys
import uuid
from typing import List, Dict, Optional, Any
from dataclasses import dataclass, field, asdict


# ============================================================
# 数据模型
# ============================================================

@dataclass
class DAGNode:
    """审批 DAG 节点"""
    id: str
    approver: str           # 审批人标识（"auto"/"EMP-XXXX"）
    approver_name: str      # 审批人姓名
    role: str               # 审批角色（"资源Owner"/"安全Owner"/"SOC"/"CISO"/"系统"）
    required: bool = True
    sla_hours: int = 0      # 该节点单独 SLA（0 表示继承全局 SLA）
    confirmation: str = ""  # "TOTP"/"JIT"/"" — 该节点要求的确认方式


@dataclass
class DAGEdge:
    """审批 DAG 边"""
    from_node: str
    to_node: str


@dataclass
class ApprovalDAG:
    """审批工作流 DAG"""
    request_id: str
    risk_level: str          # "L1"/"L2"/"L3"/"L4"
    risk_label: str          # "低风险"/"中风险"/"高风险"/"关键风险"
    risk_score: int          # 0-100
    approval_type: str       # "AUTO"/"SINGLE"/"PARALLEL"/"MULTI_APPROVAL_BLOCK"
    nodes: List[DAGNode]
    edges: List[DAGEdge]
    sla: str                 # "N/A"/"24h"/"48h"/"72h"
    escalation: str
    confirmation: str        # "无"/"需要 TOTP"/"需要 JIT"/"需要 TOTP + JIT"
    is_blocked: bool = False
    block_reason: str = ""
    sod_conflicts: List[Dict] = field(default_factory=list)
    summary: str = ""


# ============================================================
# 审批策略配置
# ============================================================

APPROVAL_STRATEGY = {
    "L1": {
        "approval_type": "AUTO",
        "sla": "N/A",
        "escalation": "无需升级（自动执行）",
        "confirmation": "无",
    },
    "L2": {
        "approval_type": "SINGLE",
        "sla": "24h",
        "escalation": "如果 24h 超时，升级至部门主管或安全Owner",
        "confirmation": "无",
    },
    "L3": {
        "approval_type": "PARALLEL",
        "sla": "48h",
        "escalation": "如果 48h 超时，升级至安全Owner上级 / SOC",
        "confirmation": "需要 JIT（临时授权最长 7 天）",
    },
    "L4": {
        "approval_type": "MULTI_APPROVAL_BLOCK",
        "sla": "72h",
        "escalation": "如果 72h 超时，立即升级至 CISO 并抄送安全委员会",
        "confirmation": "需要 TOTP + JIT",
    },
}


# ============================================================
# 示例组织数据（task-permi-001 数据基线就绪后从 data/departments.json 加载）
# ============================================================

SAMPLE_ORG = {
    "departments": {
        "RND": {
            "name": "研发部",
            "resource_owner": "EMP-2000",
            "resource_owner_name": "李技术",
            "security_owner": "EMP-5000",
            "security_owner_name": "赵安全",
            "supervisor": "EMP-2001",
            "supervisor_name": "王研发主管",
        },
        "FIN": {
            "name": "财务部",
            "resource_owner": "EMP-3000",
            "resource_owner_name": "王财务",
            "security_owner": "EMP-5000",
            "security_owner_name": "赵安全",
            "supervisor": "EMP-3001",
            "supervisor_name": "张财务主管",
        },
        "SEC": {
            "name": "安全部",
            "resource_owner": "EMP-5000",
            "resource_owner_name": "赵安全",
            "security_owner": "EMP-5000",
            "security_owner_name": "赵安全",
            "supervisor": "EMP-5001",
            "supervisor_name": "钱安全主管",
        },
        "HR": {
            "name": "人事部",
            "resource_owner": "EMP-4000",
            "resource_owner_name": "孙人事",
            "security_owner": "EMP-5000",
            "security_owner_name": "赵安全",
            "supervisor": "EMP-4001",
            "supervisor_name": "周人事主管",
        },
        "BI": {
            "name": "数据分析部",
            "resource_owner": "EMP-6000",
            "resource_owner_name": "陈数据",
            "security_owner": "EMP-5000",
            "security_owner_name": "赵安全",
            "supervisor": "EMP-6001",
            "supervisor_name": "吴数据主管",
        },
    },
    "soc": {
        "id": "EMP-9000",
        "name": "SOC安全运营中心",
    },
    "ciso": {
        "id": "EMP-9999",
        "name": "CISO首席信息安全官",
    },
}

# 部门 → 安全Owner 映射：未在 SAMPLE_ORG 中的部门默认安全Owner = EMP-5000
DEFAULT_SECURITY_OWNER_ID = "EMP-5000"
DEFAULT_SECURITY_OWNER_NAME = "赵安全"


def _get_org_info(department: str, org: Optional[Dict] = None) -> Dict[str, str]:
    """获取组织关系信息（优先传入 org，fallback 到 SAMPLE_ORG）"""
    if org is None:
        org = SAMPLE_ORG
    dep = org.get("departments", {}).get(department, {})
    return {
        "resource_owner": dep.get("resource_owner", "EMP-2000"),
        "resource_owner_name": dep.get("resource_owner_name", "李技术"),
        "security_owner": dep.get("security_owner", DEFAULT_SECURITY_OWNER_ID),
        "security_owner_name": dep.get("security_owner_name", DEFAULT_SECURITY_OWNER_NAME),
        "supervisor": dep.get("supervisor", "EMP-2001"),
        "supervisor_name": dep.get("supervisor_name", "王研发主管"),
        "soc_id": org.get("soc", {}).get("id", "EMP-9000"),
        "soc_name": org.get("soc", {}).get("name", "SOC安全运营中心"),
        "ciso_id": org.get("ciso", {}).get("id", "EMP-9999"),
        "ciso_name": org.get("ciso", {}).get("name", "CISO首席信息安全官"),
    }


# ============================================================
# DAG 构建器
# ============================================================

def _node(node_id: str, name: str, role: str, *,
          approver: Optional[str] = None,
          required: bool = True, sla_hours: int = 0,
          confirmation: str = "") -> DAGNode:
    """快捷构造 DAGNode"""
    return DAGNode(
        id=node_id,
        approver=approver if approver is not None else node_id,
        approver_name=name,
        role=role,
        required=required,
        sla_hours=sla_hours,
        confirmation=confirmation,
    )


def _edge(frm: str, to: str) -> DAGEdge:
    """快捷构造 DAGEdge"""
    return DAGEdge(from_node=frm, to_node=to)


def _build_auto_dag(org: Dict[str, str]) -> List[Any]:
    """
    快车道 AUTO DAG：
      start → auto_approved → end
    无需人工审批，系统自动通过。
    """
    nodes = [
        _node("start", "", "开始", required=False),
        _node("auto_approved", "系统", "自动审批", required=False),
        _node("end", "", "结束（已通过）", required=False),
    ]
    edges = [
        _edge("start", "auto_approved"),
        _edge("auto_approved", "end"),
    ]
    return nodes, edges


def _build_single_dag(org: Dict[str, str]) -> List[Any]:
    """
    单点审批 SINGLE DAG：
      start → appr1 (资源Owner/主管) → end
    任一审批人通过即可。
    """
    nodes = [
        _node("start", "", "开始", required=False),
        _node("appr1", org["resource_owner_name"], "资源Owner",
              approver=org["resource_owner"], required=True, sla_hours=24),
        _node("end", "", "结束", required=False),
    ]
    edges = [
        _edge("start", "appr1"),
        _edge("appr1", "end"),
    ]
    return nodes, edges


def _build_parallel_dag(org: Dict[str, str]) -> List[Any]:
    """
    并行审批 PARALLEL DAG：
      start → appr1 (资源Owner) ──→ join → end
           → appr2 (安全Owner) ──→
    两人都需批准，可并行进行。
    """
    nodes = [
        _node("start", "", "开始", required=False),
        _node("appr1", org["resource_owner_name"], "资源Owner",
              approver=org["resource_owner"], required=True, sla_hours=48),
        _node("appr2", org["security_owner_name"], "安全Owner",
              approver=org["security_owner"], required=True, sla_hours=48),
        _node("join", "", "并行汇聚（等待全部通过）", required=False),
        _node("end", "", "结束", required=False),
    ]
    edges = [
        _edge("start", "appr1"),
        _edge("start", "appr2"),
        _edge("appr1", "join"),
        _edge("appr2", "join"),
        _edge("join", "end"),
    ]
    return nodes, edges


def _build_multi_dag(org: Dict[str, str], is_hard_block: bool = False) -> List[Any]:
    """
    多方审批 MULTI_APPROVAL_BLOCK DAG（含阻断变体）。

    非阻断路径（关键风险需多方审批）：
      Stage 1: 资源Owner + 安全Owner 并行审批 → join1
      Stage 2: SOC + CISO 并行审批 → join2 → end
    需要 TOTP 确认 + JIT 短时授权。

    阻断路径（硬阻断）：
      start → blocked → end
    """
    if is_hard_block:
        nodes = [
            _node("start", "", "开始", required=False),
            _node("blocked", "系统", "系统阻断", required=False),
            _node("end", "", "结束（已阻断）", required=False),
        ]
        edges = [
            _edge("start", "blocked"),
            _edge("blocked", "end"),
        ]
        return nodes, edges

    # 正常多方审批：两阶段并行
    nodes = [
        _node("start", "", "开始", required=False),
        # Stage 1：资源Owner + 安全Owner 并行
        _node("appr1", org["resource_owner_name"], "资源Owner",
              approver=org["resource_owner"], required=True, sla_hours=72),
        _node("appr2", org["security_owner_name"], "安全Owner",
              approver=org["security_owner"], required=True, sla_hours=72),
        _node("join1", "", "第一轮并行汇聚", required=False),
        # Stage 2：SOC + CISO 并行
        _node("appr3", org["soc_name"], "SOC安全运营中心",
              approver=org["soc_id"], required=True, sla_hours=72,
              confirmation="TOTP"),
        _node("appr4", org["ciso_name"], "CISO首席信息安全官",
              approver=org["ciso_id"], required=True, sla_hours=72,
              confirmation="TOTP"),
        _node("join2", "", "第二轮并行汇聚", required=False),
        _node("end", "", "结束", required=False),
    ]
    edges = [
        _edge("start", "appr1"),
        _edge("start", "appr2"),
        _edge("appr1", "join1"),
        _edge("appr2", "join1"),
        _edge("join1", "appr3"),
        _edge("join1", "appr4"),
        _edge("appr3", "join2"),
        _edge("appr4", "join2"),
        _edge("join2", "end"),
    ]
    return nodes, edges


# ============================================================
# DAG 编排主函数
# ============================================================

def orchestrate(
    risk_result: Dict[str, Any],
    org_info: Optional[Dict[str, str]] = None,
    request_id: Optional[str] = None,
    department: str = "RND",
) -> ApprovalDAG:
    """
    根据风险评分 + 组织关系编排审批 DAG。

    Args:
        risk_result: risk-intel 引擎输出的风险评估结果，至少包含:
            - score (int): 风险评分 0-100
            - risk_level (str): "L1"/"L2"/"L3"/"L4"
            - risk_label (str): "低风险"/"中风险"/"高风险"/"关键风险"
            - decision_type (str): "auto_approve"/"single_approval"/"parallel_approval"/"block"
            - is_blocked (bool)
            - block_reason (str, optional)
            - sod_conflicts (list, optional)
        org_info: 组织关系字典，含 resource_owner/security_owner/supervisor 等
        request_id: 请求 ID（不提供则自动生成）
        department: 部门代码（"RND"/"FIN"/"SEC"/"HR"/"BI"），仅在 org_info 为空时用于 fallback

    Returns:
        ApprovalDAG: 完整的审批 DAG
    """
    if request_id is None:
        request_id = f"REQ-{uuid.uuid4().hex[:12].upper()}"

    # --- 1. 提取风险数据 ---
    score = risk_result.get("score", 0)
    risk_level = risk_result.get("risk_level", "L1")
    risk_label = risk_result.get("risk_label", "低风险")
    decision_type = risk_result.get("decision_type", "auto_approve")
    is_blocked = risk_result.get("is_blocked", False)
    block_reason = risk_result.get("block_reason", "")
    sod_conflicts = risk_result.get("sod_conflicts", [])

    # --- 2. 解析组织关系 ---
    if org_info is None:
        org_info = _get_org_info(department)

    # --- 3. 选择审批策略 ---
    strategy = APPROVAL_STRATEGY.get(risk_level, APPROVAL_STRATEGY["L1"])
    approval_type = strategy["approval_type"]
    sla = strategy["sla"]
    escalation = strategy["escalation"]
    confirmation = strategy["confirmation"]

    # --- 4. 硬阻断覆盖 ---
    # 如果风险引擎明确返回 block（如 super_admin、SoD 硬阻断），
    # 则审批类型强制为 MULTI_APPROVAL_BLOCK 且标记为阻断
    hard_block = False
    if is_blocked:
        approval_type = "MULTI_APPROVAL_BLOCK"
        hard_block = True
        # 阻断时 confirmation 升级
        confirmation = "需要 TOTP + JIT（已阻断：需安全委员会特批 + CISO 审批）"

    # --- 5. 若 SoD 冲突但未阻断（如 L4 但 decision_type=multi_approval），
    #       审批类型已为 MULTI_APPROVAL_BLOCK ---
    # 注意：risk-intel 中 SoD 冲突分 40 分 + 起步 80 = L4，
    #       此时 decision_type 为 multi_approval 或 block。
    #       如果 block → 走 hard_block 分支；
    #       如果 multi_approval → 走正常多方审批分支。

    # --- 6. 构建 DAG 节点与边 ---
    approval_type_map = {
        "AUTO": ("AUTO", False),
        "SINGLE": ("SINGLE", False),
        "PARALLEL": ("PARALLEL", False),
    }

    effective_type = approval_type
    if approval_type not in approval_type_map:
        effective_type = "MULTI_APPROVAL_BLOCK"

    if effective_type == "AUTO":
        nodes, edges = _build_auto_dag(org_info)
    elif effective_type == "SINGLE":
        nodes, edges = _build_single_dag(org_info)
    elif effective_type == "PARALLEL":
        nodes, edges = _build_parallel_dag(org_info)
    else:  # MULTI_APPROVAL_BLOCK
        nodes, edges = _build_multi_dag(org_info, is_hard_block=hard_block)

    # --- 7. 构造 summary ---
    summary_parts = [f"风险等级: {risk_level} ({risk_label}, 评分 {score}/100)"]
    if is_blocked:
        summary_parts.append(f"状态: 已阻断 — {block_reason}")
    summary_parts.append(f"审批类型: {approval_type}")
    summary_parts.append(f"SLA: {sla}")
    summary_parts.append(f"确认方式: {confirmation}")
    if sod_conflicts:
        summary_parts.append(
            f"SoD 冲突: {len(sod_conflicts)} 条 — "
            + "; ".join(c.get("rule", "?") for c in sod_conflicts)
        )

    dag = ApprovalDAG(
        request_id=request_id,
        risk_level=risk_level,
        risk_label=risk_label,
        risk_score=score,
        approval_type=approval_type,
        nodes=nodes,
        edges=edges,
        sla=sla,
        escalation=escalation,
        confirmation=confirmation,
        is_blocked=is_blocked,
        block_reason=block_reason,
        sod_conflicts=sod_conflicts,
        summary="\n".join(summary_parts),
    )
    return dag


# ============================================================
# 序列化输出
# ============================================================

def dag_to_dict(dag: ApprovalDAG) -> Dict[str, Any]:
    """将 ApprovalDAG 转为字典（适合 JSON 输出）"""
    return {
        "request_id": dag.request_id,
        "risk_level": dag.risk_level,
        "risk_label": dag.risk_label,
        "risk_score": dag.risk_score,
        "approval_type": dag.approval_type,
        "nodes": [
            {
                "id": n.id,
                "approver": n.approver,
                "approver_name": n.approver_name,
                "role": n.role,
                "required": n.required,
                "sla_hours": n.sla_hours,
                "confirmation": n.confirmation,
            }
            for n in dag.nodes
        ],
        "edges": [
            {"from": e.from_node, "to": e.to_node} for e in dag.edges
        ],
        "sla": dag.sla,
        "escalation": dag.escalation,
        "confirmation": dag.confirmation,
        "is_blocked": dag.is_blocked,
        "block_reason": dag.block_reason,
        "sod_conflicts": dag.sod_conflicts,
    }


def dag_to_mermaid(dag: ApprovalDAG) -> str:
    """生成 Mermaid 流程图文本"""
    lines = ["graph TD"]
    node_labels = {
        "start": "((▶ 开始))",
        "end": "((✓ 结束))",
        "join": "{⚡ 并行汇聚}",
        "join1": "{⚡ 第一轮汇聚}",
        "join2": "{⚡ 第二轮汇聚}",
        "auto_approved": "[系统自动通过]",
        "blocked": "[🚫 已阻断]",
    }

    for n in dag.nodes:
        if n.id not in node_labels:
            label = f"{n.approver_name} ({n.role})"
            if n.confirmation:
                label += f"<br/>🔐 {n.confirmation}"
            node_labels[n.id] = f'["{label}"]'

    for nid, label in node_labels.items():
        lines.append(f"    {nid}{label}")

    for e in dag.edges:
        lines.append(f"    {e.from_node} --> {e.to_node}")

    return "\n".join(lines)


def dag_to_ascii(dag: ApprovalDAG) -> str:
    """生成 ASCII 文本版审批路径（终端友好）"""
    lines = []
    lines.append("=" * 64)
    lines.append(f"  审批 DAG: {dag.request_id}")
    lines.append(f"  风险: {dag.risk_level} ({dag.risk_label}) | 评分: {dag.risk_score}/100")
    lines.append(f"  类型: {dag.approval_type} | SLA: {dag.sla} | 确认: {dag.confirmation}")
    if dag.is_blocked:
        lines.append(f"  🚫 阻断原因: {dag.block_reason}")
    lines.append("=" * 64)

    # 按拓扑顺序列出节点
    for n in dag.nodes:
        icon = {
            "开始": "▶",
            "结束": "✓",
            "结束（已通过）": "✓",
            "结束（已阻断）": "🚫",
            "自动审批": "⚡",
            "并行汇聚": "⏳",
            "第一轮并行汇聚": "⏳",
            "第二轮并行汇聚": "⏳",
            "系统阻断": "🚫",
            "已阻断": "🚫",
        }.get(n.role, "👤")

        extra = ""
        if n.confirmation:
            extra = f" [🔐{n.confirmation}]"
        if n.sla_hours > 0:
            extra += f" [⏱{n.sla_hours}h]"

        lines.append(f"  {icon} [{n.id}] {n.approver_name} — {n.role}{extra}")

    lines.append("-" * 64)
    lines.append("  审批路径:")
    for e in dag.edges:
        lines.append(f"    {e.from_node} → {e.to_node}")

    lines.append("=" * 64)
    lines.append(f"  升级路径: {dag.escalation}")
    return "\n".join(lines)


# ============================================================
# 演示用例（验收基准）
# ============================================================

DEMO_CASES = [
    {
        "name": "验收用例 1：关键风险—SoD冲突—多方审批+TOTP+JIT（score 91）",
        "risk_result": {
            "score": 91,
            "risk_level": "L4",
            "risk_label": "关键风险",
            "decision_type": "block",
            "decision_desc": "直接阻断 — SoD 硬性禁配冲突",
            "is_blocked": True,
            "block_reason": (
                "SoD 硬性禁配冲突: SOD-01（供应商银行账户修改 vs 付款操作）。"
                "申请者持有 MODIFY_SUPPLIER_BANK_ACCOUNT，冲突权限 PAY_WRITE。"
                "需安全委员会特批并经 CISO 审批后方可例外授予。"
            ),
            "sod_conflicts": [
                {
                    "pair": ["modify_supplier_bank_account", "pay_write"],
                    "rule": "SOD-01",
                    "name": "供应商银行账户修改 vs 付款操作",
                    "severity": "HARD_BLOCK",
                }
            ],
            "reasons": [
                {"factor": "SoD冲突（硬性禁配）", "score": 40},
                {"factor": "数据密级", "score": 30},
                {"factor": "权限敏感度", "score": 20},
                {"factor": "权限集中度", "score": 1},
            ],
        },
        "department": "FIN",
    },
    {
        "name": "验收用例 2：中风险—单点审批（score 45）",
        "risk_result": {
            "score": 45,
            "risk_level": "L2",
            "risk_label": "中风险",
            "decision_type": "single_approval",
            "decision_desc": "直属负责人或资源Owner单点审批",
            "is_blocked": False,
            "sod_conflicts": [],
            "reasons": [
                {"factor": "数据密级", "score": 15, "reason": "L3 敏感"},
                {"factor": "权限敏感度", "score": 20, "reason": "高危"},
                {"factor": "权限集中度", "score": 10, "reason": "已有 7 项权限"},
            ],
        },
        "department": "RND",
    },
    {
        "name": "演示用例 3：低风险—快车道自动通过（score 5）",
        "risk_result": {
            "score": 5,
            "risk_level": "L1",
            "risk_label": "低风险",
            "decision_type": "auto_approve",
            "decision_desc": "自动执行，事后通知",
            "is_blocked": False,
            "sod_conflicts": [],
            "reasons": [
                {"factor": "数据密级", "score": 0, "reason": "L2 内部"},
                {"factor": "权限敏感度", "score": 0, "reason": "标准"},
                {"factor": "权限集中度", "score": 5, "reason": "已有 3 项权限"},
            ],
        },
        "department": "RND",
    },
    {
        "name": "演示用例 4：高风险—资源Owner+安全Owner并行审批（score 75）",
        "risk_result": {
            "score": 75,
            "risk_level": "L3",
            "risk_label": "高风险",
            "decision_type": "parallel_approval",
            "decision_desc": "资源Owner + 安全Owner并行审批",
            "is_blocked": False,
            "sod_conflicts": [],
            "reasons": [
                {"factor": "数据密级", "score": 30, "reason": "L4 高敏感"},
                {"factor": "权限敏感度", "score": 20, "reason": "高危"},
                {"factor": "权限集中度", "score": 15, "reason": "已有 12 项权限"},
                {"factor": "角色风险基线", "score": 10, "reason": "PAY_CORE_ROLE"},
            ],
        },
        "department": "FIN",
    },
    {
        "name": "演示用例 5：关键风险—SoD冲突不阻断但多方审批（score 85，L4/multi_approval）",
        "risk_result": {
            "score": 85,
            "risk_level": "L4",
            "risk_label": "关键风险",
            "decision_type": "multi_approval",
            "decision_desc": "多方审批 + TOTP + JIT",
            "is_blocked": False,
            "sod_conflicts": [
                {
                    "pair": ["salary_read", "salary_modify"],
                    "rule": "SOD-04",
                    "name": "薪酬数据读取 vs 薪酬数据修改",
                    "severity": "HARD_BLOCK",
                }
            ],
            "reasons": [
                {"factor": "SoD冲突（硬性禁配）", "score": 40},
                {"factor": "数据密级", "score": 30, "reason": "L4 高敏感"},
                {"factor": "权限敏感度", "score": 15, "reason": "高危"},
            ],
        },
        "department": "HR",
    },
]


# ============================================================
# 自检：验证所有验收基准
# ============================================================

def run_demo() -> bool:
    """运行所有演示用例并返回全部通过（True/False）"""
    all_passed = True
    for i, case in enumerate(DEMO_CASES):
        print(f"\n{'='*64}")
        print(f"  [{i+1}] {case['name']}")
        print(f"{'='*64}")

        dag = orchestrate(
            risk_result=case["risk_result"],
            department=case.get("department", "RND"),
        )

        print(dag_to_ascii(dag))
        print()

        # 验收校验
        score = case["risk_result"]["score"]
        atype = dag.approval_type
        if score >= 80:
            if atype != "MULTI_APPROVAL_BLOCK":
                print(f"  ❌ 验收失败: score={score} 期望 MULTI_APPROVAL_BLOCK 但得到 {atype}")
                all_passed = False
            else:
                print(f"  ✅ 验收通过: score={score} → {atype} (含 TOTP+JIT)")
        elif 60 <= score <= 79:
            if atype != "PARALLEL":
                print(f"  ❌ 验收失败: score={score} 期望 PARALLEL 但得到 {atype}")
                all_passed = False
            else:
                print(f"  ✅ 验收通过: score={score} → {atype}")
        elif 30 <= score <= 59:
            if atype != "SINGLE":
                print(f"  ❌ 验收失败: score={score} 期望 SINGLE 但得到 {atype}")
                all_passed = False
            else:
                print(f"  ✅ 验收通过: score={score} → {atype}")
        elif 0 <= score <= 29:
            if atype != "AUTO":
                print(f"  ❌ 验收失败: score={score} 期望 AUTO 但得到 {atype}")
                all_passed = False
            else:
                print(f"  ✅ 验收通过: score={score} → {atype}")

    print(f"\n{'='*64}")
    status = "✅ 全部通过" if all_passed else "❌ 存在失败用例"
    print(f"  验收结果: {status}")
    print(f"{'='*64}")
    return all_passed


# ============================================================
# CLI 入口
# ============================================================

def main():
    if len(sys.argv) < 2:
        print("用法: python approval_dag.py '<JSON_INPUT>' | --file input.json | --demo | --json '<JSON_INPUT>'")
        print()
        print("JSON 输入格式:")
        print(json.dumps({
            "risk_result": {
                "score": 45,
                "risk_level": "L2",
                "risk_label": "中风险",
                "decision_type": "single_approval",
                "decision_desc": "...",
                "is_blocked": False,
                "sod_conflicts": [],
                "reasons": [...],
            },
            "department": "RND",
            "request_id": "REQ-001",
            "organization": {
                "resource_owner": "EMP-2000",
                "resource_owner_name": "李技术",
                "security_owner": "EMP-5000",
                "security_owner_name": "赵安全",
                "supervisor": "EMP-2001",
                "supervisor_name": "王研发主管",
            },
        }, indent=2, ensure_ascii=False))
        sys.exit(1)

    if sys.argv[1] == "--demo":
        run_demo()
        return

    # JSON 输入
    if sys.argv[1] == "--file":
        if len(sys.argv) < 3:
            print("用法: --file <path>", file=sys.stderr)
            sys.exit(1)
        with open(sys.argv[2], "r") as f:
            data = json.load(f)
    elif sys.argv[1] == "--json":
        if len(sys.argv) < 3:
            print("用法: --json '<JSON_STRING>'", file=sys.stderr)
            sys.exit(1)
        data = json.loads(sys.argv[2])
    else:
        data = json.loads(sys.argv[1])

    # 提取参数
    risk_result = data.get("risk_result", {})
    department = data.get("department", "RND")
    request_id = data.get("request_id")
    org_info = data.get("organization")

    if not risk_result:
        print("错误: 缺少 risk_result 字段", file=sys.stderr)
        sys.exit(1)

    dag = orchestrate(
        risk_result=risk_result,
        org_info=org_info,
        request_id=request_id,
        department=department,
    )

    # 输出
    print(dag_to_ascii(dag))
    print()
    print("--- Mermaid ---")
    print(dag_to_mermaid(dag))
    print()
    print("--- JSON ---")
    print(json.dumps(dag_to_dict(dag), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
