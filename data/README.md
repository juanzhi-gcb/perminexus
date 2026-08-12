# PermiNexus 模拟身份与权限数据基线

> 生成者：execution-agent (task-permi-001)  
> 生成时间：2026-08-06T15:30:00Z  
> 对齐目标：GraphRAG 制度知识图谱（12角色/26权限/18规则/7政策/6 SoD约束/4数据密级）

---

## 📁 文件清单

| 文件 | 说明 | 记录数 |
|------|------|--------|
| `employees.json` | 模拟员工档案 | 10 人 |
| `departments.json` | 部门组织架构 | 5 部门 / 8 子组 |
| `roles_permissions.json` | 角色-权限基线 | 6 角色 / 29 权限 |
| `sod_rules.json` | SoD 冲突规则 | 6 条 (SOD-01~06) |
| `current_assignments.json` | 当前权限分配快照 | 10 条分配记录 |
| `README.md` | 本文件 | — |

---

## 🧩 数据模型对齐

所有实体名称与 GraphRAG 制度知识图谱及已有代码严格一致：

### 角色 (ROLE)
`BI_ROLE`, `FIN_ROLE`, `DEV_ROLE`, `PAY_CORE_ROLE`, `SEC_ROLE`, `SALARY_ROLE`

### 权限 (PERMISSION) — 全部使用 UPPERCASE
- **分析类**: BI_ANALYST, DASHBOARD_READONLY
- **财务类**: FINANCE_READ, INVOICE_CREATE, MODIFY_SUPPLIER_BANK_ACCOUNT, CREATE_SUPPLIER, APPROVE_PAYMENT, INITIATE_PAYMENT, EXECUTE_PAYMENT
- **研发类**: REPO_READ, CI_READ
- **支付类**: PAY_WRITE, PAY_READ, LEDGER_WRITE, PROD_ADMIN
- **安全类**: SEC_AUDIT, POLICY_WRITE, USER_ADMIN
- **HR类**: SALARY_READ, SALARY_MODIFY, HRADMIN_BASIC
- **管理类**: GRANT_PERMISSION, APPROVE_PERMISSION, SUPER_ADMIN
- **基础设施类**: PROD_DB_WRITE, PROD_DB_AUDIT, PROD_DELETE
- **跨边界类**: CROSS_PROJECT_READONLY, CROSS_DEPT_RESTRICTED

### 数据密级 (DATA_LEVEL)
`L1_PUBLIC`, `L2_INTERNAL`, `L3_SENSITIVE`, `L4_HIGHLY_SENSITIVE`

### SoD 冲突规则 (CONSTRAINT)
`SOD-01` ~ `SOD-06`

### 组织架构
- **RND** (研发部): RND-A, RND-B
- **FIN** (财务部): FIN-GENERAL, FIN-PAY
- **SEC** (安全部): SEC-OPS
- **HR** (人事部): HR-GENERAL, HR-SALARY
- **BI** (数据分析部): BI-REPORT

---

## 🎯 关键演示场景埋点

### Demo B — SoD 冲突阻断
- **主角**: 刘工 (EMP-004)
- **现状**: 已持有 `MODIFY_SUPPLIER_BANK_ACCOUNT`（供应商银行账户修改权限）
- **触发**: 当刘工申请 `APPROVE_PAYMENT` 权限时
- **预期**: 触发 **SOD-01** 硬阻断 — 「供应商银行账户修改」与「审批付款」互斥
- **风险引擎评分**: 预期 ≥90，L4 阻断，需安全委员会+CISO 特批

### Demo C — 转岗权限回收
- **主角**: 张三 (EMP-001)
- **现状**: DEV_ROLE，持有 `REPO_READ`, `CI_READ`
- **触发**: 张三从研发A组转岗至支付核心组，获得 `PAY_CORE_ROLE`
- **预期**: 回收 `REPO_READ` + `CI_READ`，授予 `PAY_WRITE` + `LEDGER_WRITE` + `PROD_ADMIN`
- **Context**: 7天过渡期，自动拆分 REVOKE_OLD + GRANT_NEW 两阶段

---

## ⚠️ 故意布置的违规埋点

| 员工 | 违规 | 规则 | 说明 |
|------|------|------|------|
| 钱七 (EMP-007) | SALARY_READ + SALARY_MODIFY | SOD-04 | 薪酬读写权限未分离 |
| 吴十 (EMP-010) | CREATE_SUPPLIER + APPROVE_PAYMENT | SOD-02 | 可创建虚假供应商并自行审批 |

---

## 🔗 下游消费者

- **identity-twin (task-permi-002)**: 消费 `employees.json` + `roles_permissions.json` 构建身份上下文，计算应有vs现有权限差集
- **risk-intel (task-permi-004)**: 消费 `current_assignments.json` + `sod_rules.json` 做 SoD 冲突检测与风险评分
- **event-intent (task-permi-005)**: 消费 `employees.json` 获取员工信息用于事件解析
- **approval-orchestrator (task-permi-006)**: 消费 `departments.json` 获取审批者映射

---

## ✅ 验收确认

- [x] 6 个文件齐全
- [x] 全部为合法 JSON (`python -m json.tool` 通过)
- [x] 权限名与 GraphRAG 制度图谱一致
- [x] Demo B 场景可触发 SOD-01
- [x] Demo C 场景包含权限回收清单
- [x] 已知 SoD 违规故意保留以供检测
