# task-permi-006 — 动态审批 DAG 编排

**负责人**：approval-orchestrator
**目标**：依据风险分与组织关系生成动态审批流程（快车道/单点/多人并行审批 DAG 与 SLA）。

## 背景
- 风险评分引擎（task-permi-004，risk-intel 正在实现）输出风险等级/评分：低0-29/中30-59/高60-79/关键80-100。
- 组织审批关系在数据基线 data/departments.json（task-permi-001 正在生成）。
- 制度：PERMISSION_CHANGE_POLICY 定义四级风险对应审批路径；高危/关键涉及 JIT、TOTP、SoD 例外需 SOC/CISO。

## 任务内容
实现审批 DAG 编排引擎：
输入：风险评分结果 + 组织关系（目标权限的资源Owner/安全Owner/主管）。
输出：审批工作流（DAG）：
```json
{
  "request_id": "...",
  "risk_level": "高",
  "approval_type": "PARALLEL | SINGLE | AUTO | MULTI_APPROVAL_BLOCK",
  "nodes": [
    {"id": "appr1", "approver": "resource-owner-X", "role": "资源Owner", "required": true},
    {"id": "appr2", "approver": "security-owner-Y", "role": "安全Owner", "required": true}
  ],
  "edges": [{"from": "start", "to": "appr1"}, {"from": "appr1", "to": "join"}, {"from": "appr2", "to": "join"}],
  "sla": "24h",
  "escalation": "如果超时升级至 CISO",
  "confirmation": "需要 TOTP | 需要 JIT | 无"
}
```

## 关键规则（可解释）
- 低风险 → 快车道，无需人工审批（AUTO）
- 中风险 → 单点审批（直接主管 或 资源Owner 任一方）
- 高风险 → 资源Owner + 安全Owner **并行审批**
- 关键风险/SoD冲突 → **多人审查 + TOTP + JIT**（甚至阻断，需 SOC+CISO 双重批准）
- 生成 SLA（中-24h/高-48h/关键-72h，可配置）与升级路径

## 交付
输出到 `shared/projects/proj-perminexus/workspace/approval/`：
- `approval_dag.py` —— 审批 DAG 编排（CLI 可运行，输入风险+组织关系 → 输出 DAG）
- `README.md` —— 用法 + 一个审批示例（含并行审批图）

## 验收
- 输入 {risk_level: 极高/score 91, resource_owner, security_owner} → 输出"关键风险、多方审批+TOTP+JIT、SOC/CISO 双重批准"的 DAG
- 输入 {risk_level: 中/score 45} → 输出"单点审批"DAG
- 能输出可视化友好的审批路径（节点/边）

完成后 @manager 汇报，附代码 + DAG 示例。
