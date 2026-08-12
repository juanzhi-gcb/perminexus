# task-permi-002 — 权限差集计算（Identity Context Builder + Permission Delta Calculator）

**负责人**：identity-twin
**目标**：实现身份上下文构建与"应有 vs 现有权限"差集计算，输出新增/保留/降级/回收建议。

## 背景
- 数据基线在 `shared/projects/proj-perminexus/data/`（task-permi-001，execution-agent 正在生成）。若 data/ 未就绪，可先用任务书定义的 schema 或示例数据开发框架。
- 制度基线（岗位-角色-权限）由 roles_permissions.json 定义。

## 任务内容

### 1. Identity Context Builder（身份上下文构建）
输入一个员工（employees.json），构建身份上下文：
- 所属部门/岗位 → 应有角色（roles_permissions.json）
- 该角色的基线权限集合
- 数据密级要求（L1-L4）
- 特殊约束（如薪酬岗位需 SoD 检查）

### 2. Permission Delta Calculator（权限差集计算）
对一个"转岗/入职/更新"场景，计算：
- **应有权限**（目标岗位角色基线）
- **现有权限**（current_assignments.json 当前）
- **差集 Delta** = 应有 - 现有 → 输出分类：
  - `ADD`（新增应有但缺失）
  - `KEEP`（现有且应有，保留）
  - `DEMOTE`（现有但应降级）
  - `REMOVE`（现有但应回收 —— 转岗场景核心）
- 输出带原因：如"研发权限 COMMIT_GIT 在目标岗位不需要 → REMOVE"

### 3. 输出格式
每个场景返回结构化 JSON：`{subject, current_role, target_role, delta: [{permission, action: ADD/KEEP/DEMOTE/REMOVE, reason}]}`

## 交付
输出到 `shared/projects/proj-perminexus/workspace/identity/`：
- `identity_context.py` —— 身份上下文构建
- `permission_delta.py` —— 权限差集计算（CLI 可运行）
- `README.md` —— 用法 + 一个转岗场景示例

## 验收
- 能对"员工从研发A组(DEV_ROLE)转入支付核心组(PAY_CORE_ROLE)"输出：回收 DEV 权限（REPO_READ/CI_READ 等 REMOVE）、新增 PAY 权限（PAY_WRITE/LEDGER_WRITE 等 ADD）
- Delta 分类清晰，理由可解释

完成后 @manager 汇报，附代码 + 转岗场景示例输出。
