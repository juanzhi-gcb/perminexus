# task-permi-005 — 事件感知与意图解析（Event & Intent 结构化治理任务）

**负责人**：event-intent
**目标**：实现业务事件感知与治理意图解析，输出结构化治理任务 JSON（target/action/resource/context）。

## 背景
- PermiNexus 是事件驱动的 IGA 治理中枢。真实业务事件（转岗、权限申请、离职、提权、审计触发）→ 解析为结构化治理任务，供后续 Agent（identity-twin/risk-intel/approval-orchestrator）消费。
- 数据基线在 `shared/projects/proj-perminexus/data/`（task-permi-001 正在生成）。

## 任务内容
实现一个事件感知 + 意图解析引擎：
输入：自然语言的业务事件描述（或 MCP 飞书事件/工单文本）。
输出：结构化的治理任务 JSON：
```json
{
  "event_type": "PERMISSION_REQUEST | TRANSFER | OFFBOARDING | JIT_REVOKE | INHERIT",
  "subject": "员工标识",
  "target_role": "目标岗位/角色(如有)",
  "action": "GRANT | REVOKE | RETAIN | DEMOTE | APPROVE",
  "resource": ["目标权限(多个)"],
  "context": {
     "source_dept": "来源部门",
     "target_dept": "目标部门",
     "requested_permissions": [...],
     "trigger": "业务触发源描述",
     "priority": "高/中/低"
  },
  "request_id": "唯一批次号"
}
```

## 关键能力
- 识别事件类型（申请/转岗/离职/JIT回收）
- 抽取主体、目标、资源、上下文
- 生成 request_id（幂等批次号）
- 支持从模拟事件流（一批 JSON 事件）批量解析

## 交付
输出到 `shared/projects/proj-perminexus/workspace/event/`：
- `event_parser.py` —— 事件→治理任务解析（CLI：输入事件文本/文件，输出 JSON）
- `sample_events.json` —— 3-5 个示例事件（含 Demo B 权限申请、Demo C 转岗）
- `README.md` —— 用法 + 解析示例

## 验收
能解析以下两类事件并输出结构化任务：
1. (Demo B) "财务部刘工申请 APPROVE_PAYMENT 权限，因为他要处理供应商付款审批"
2. (Demo C) "研发部张三从 DEV_ROLE 转岗至 PAY_CORE_ROLE，部门从研发A组改为支付核心组"

完成后 @manager 汇报，附代码 + 解析示例。
