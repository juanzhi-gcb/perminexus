# event_parser — PermiNexus 事件感知与意图解析引擎

将自然语言业务事件解析为结构化治理任务 JSON，供下游 Agent（identity-twin / risk-intel / approval-orchestrator / execution-agent）消费。

## 快速开始

### 单条事件解析

```bash
python event_parser.py "财务部刘工申请 APPROVE_PAYMENT 权限，因为他要处理供应商付款审批"
```

### 批量解析（从 JSON 文件）

```bash
python event_parser.py --file sample_events.json --pretty
```

### 输出到文件

```bash
python event_parser.py "研发部张三从 DEV_ROLE 转岗至 PAY_CORE_ROLE，部门从研发A组改为支付核心组" --output result.json
```

## 支持的事件类型

| 事件类型 | 说明 | 示例场景 |
|---------|------|---------|
| `PERMISSION_REQUEST` | 权限申请 | 员工申请新权限 |
| `TRANSFER` | 转岗/部门调整 | 员工从开发组转入支付核心组 |
| `OFFBOARDING` | 离职 | 员工离职触发全量权限回收 |
| `JIT_REVOKE` | 临时权限到期回收 | JIT 临时授权到期自动回收 |
| `INHERIT` | 权限继承 | 组织架构调整导致权限继承 |

## 输出结构

```json
{
  "event_type": "PERMISSION_REQUEST | TRANSFER | OFFBOARDING | JIT_REVOKE | INHERIT",
  "subject": "员工标识（刘工 / 张三 等）",
  "target_role": "目标岗位/角色（如 PAY_CORE_ROLE）",
  "action": "GRANT | REVOKE | RETAIN | DEMOTE | APPROVE",
  "resource": ["权限列表"],
  "context": {
    "source_dept": "来源部门",
    "target_dept": "目标部门（转岗场景）",
    "source_role": "原角色（转岗场景）",
    "target_role": "新角色（转岗场景）",
    "requested_permissions": ["..."],
    "trigger": "业务触发源描述",
    "priority": "高 | 中 | 低",
    "pending_actions": ["GRANT", "REVOKE"],
    "transition_period_days": 7
  },
  "request_id": "req-{EVENT_TYPE}-{timestamp}-{uuid8}",
  "events": [...]  // 转岗场景拆分为多个子任务
}
```

### 转岗任务拆分

转岗事件自动拆分为两个子任务：
- **REVOKE_OLD**：回收旧角色权限（含 7 天过渡期）
- **GRANT_NEW**：开通新角色权限

## 解析示例

### Demo B — 权限申请

**输入**：
```
财务部刘工申请 APPROVE_PAYMENT 权限，因为他要处理供应商付款审批
```

**输出**：
```json
{
  "event_type": "PERMISSION_REQUEST",
  "subject": "刘工",
  "target_role": null,
  "action": "APPROVE",
  "resource": ["APPROVE_PAYMENT", "付款审批"],
  "context": {
    "source_dept": "财务部",
    "requested_permissions": ["APPROVE_PAYMENT", "付款审批"],
    "trigger": "他要处理供应商付款审批",
    "priority": "中"
  },
  "request_id": "req-PERMISSION_REQUEST-20260806-xxxxxxxx"
}
```

### Demo C — 转岗

**输入**：
```
研发部张三从 DEV_ROLE 转岗至 PAY_CORE_ROLE，部门从研发A组改为支付核心组
```

**输出**：
```json
{
  "event_type": "TRANSFER",
  "subject": "张三",
  "target_role": "PAY_CORE_ROLE",
  "action": "GRANT",
  "resource": ["DEV_ROLE", "PAY_CORE_ROLE"],
  "context": {
    "source_dept": "研发A组",
    "target_dept": "支付核心组",
    "source_role": "DEV_ROLE",
    "target_role": "PAY_CORE_ROLE",
    "pending_actions": ["GRANT", "REVOKE"],
    "priority": "高"
  },
  "events": [
    {
      "sub_type": "REVOKE_OLD",
      "action": "REVOKE",
      "target_role": "DEV_ROLE",
      "context": { "transition_period_days": 7 }
    },
    {
      "sub_type": "GRANT_NEW",
      "action": "GRANT",
      "target_role": "PAY_CORE_ROLE"
    }
  ]
}
```

### 其他示例

**离职**：
```
销售部王五因个人原因离职，最后工作日为下周五，需要回收所有系统权限并生成审计证据包
```
→ `OFFBOARDING` / `REVOKE` / 优先级 `高`

**JIT 回收**：
```
支付核心组李四申请的临时 prod_admin 权限已到期，系统需自动回收该高危权限
```
→ `JIT_REVOKE` / `REVOKE` / `PROD_ADMIN` / 优先级 `高`

**权限继承**：
```
运维部赵六因部门组织架构调整，继承上级安全管理员的部分审计日志访问权限
```
→ `INHERIT` / `GRANT` / 优先级 `低`

## 优先级判定规则

| 条件 | 优先级 |
|------|--------|
| 离职事件 | 高 |
| L4 高敏感权限（prod_admin, pay_write, SEC_ROLE 等） | 高 |
| JIT 权限回收（无 L4 资源时） | 中 |
| L3 敏感权限（salary_read, finance_read, APPROVE_PAYMENT 等） | 中 |
| L2 内部权限（DEV_ROLE, BI_ROLE 等） | 低 |
| 文本含"安全委员会""超级管理员"等关键词 | 高 |

## 幂等性

每个解析结果包含唯一的 `request_id`（`req-{类型}-{时间戳}-{uuid8}`），支持幂等去重。
转岗场景拆分的子任务共享同一 `request_id` 前缀，便于关联。

## 示例事件集

`sample_events.json` 包含 5 个覆盖全部事件类型的示例事件，可用于批量测试：

```bash
python event_parser.py --file sample_events.json --pretty
```
