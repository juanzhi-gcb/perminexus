# task-permi-001 — 模拟身份与权限数据基线

**负责人**：execution-agent
**目标**：建立一套模拟的员工、部门、岗位、角色、权限、SoD 规则的 JSON 数据基线，作为整个 PermiNexus 演示系统的数据输入。**数据模型须与已建成的 GraphRAG 制度知识图谱对齐**。

## 背景：制度图谱已定义的数据模型

GraphRAG 已从制度文档抽取了以下实体类型（你应遵循相同的命名与结构）：
- **ROLE**（角色）：`BI_ROLE`, `FIN_ROLE`, `DEV_ROLE`, `PAY_CORE_ROLE`, `SEC_ROLE`, `SALARY_ROLE` 等
- **PERMISSION**（权限）：`BI_ANALYST`, `FINANCE_READ`, `PROD_ADMIN`, `PAY_WRITE`, `LEDGER_WRITE`, `SEC_AUDIT`, `SALARY_READ`, `SOD_*` 相关
- **DATA_LEVEL**（数据密级）：`L1_PUBLIC`, `L2_INTERNAL`, `L3_SENSITIVE`, `L4_HIGHLY_SENSITIVE`
- **CONSTRAINT**（SoD 约束）：`SOD-01`~`SOD-06`
- **POLICY**（政策）：`PERMISSION_BASELINE_POLICY`, `SOD_POLICY`, `DATA_CLASSIFICATION_POLICY`, `PERMISSION_CHANGE_POLICY`, `JIT_POLICY`, `LIFECYCLE_GOVERNANCE_POLICY`

## 交付：JSON 数据基线（你负责编写）

输出到 `shared/projects/proj-perminexus/data/` 目录，建议包含以下文件：

1. **employees.json** —— 模拟员工（8-12 人）：id、姓名、部门、岗位、角色归属、现有权限、职级、直属主管
   - 示例：研发 A 组转岗支付核心组的员工、财务部想申请付款审批权限的员工等（为 Demo B/C 埋点）
2. **departments.json** —— 部门/组织架构（研发部、财务部、安全部、人事部、风控部等 + 资源Owner/审批者映射）
3. **roles_permissions.json** —— 岗位-角色-权限基线（每个 ROLE 应有/应有哪些 PERMISSION，含数据密级 L1-L4）
4. **sod_rules.json** —— SoD 冲突规则（对照 SOD-01~06：冲突权限对 + 处置策略）
5. **current_assignments.json** —— 当前权限分配（员工↔权限现状，含**故意设置的 SoD 冲突**和**越权账号**，供演示检测）
6. **README.md** —— 数据说明 + 关键场景埋点说明

## 数据设计要求
- **一致性**：角色、权限、密级、SoD 与 GraphRAG 制度图谱名词一致（不要另造，除非确有必要并注明）
- **为演示埋点**：
  - Demo B（SoD 冲突）：某财务员工**已有** `MODIFY_SUPPLIER_BANK_ACCOUNT`（改供应商银行账户），演示他要申请 `APPROVE_PAYMENT`（批准付款）→ 触发 SOD-01/02
  - Demo C（转岗回收）：某员工从**研发 A 组**（DEV_ROLE + REPO_READ/CI_READ）转入**支付核心组**（PAY_CORE_ROLE + PAY_WRITE/LEDGER_WRITE）→ 需回收研发权限
- **可执行**：文件是合法 JSON，字段清晰，供后续 risk-intel/identity-twin 直接消费

## 验收标准
- 6 个 JSON/README 文件齐全，合法 JSON，能被 python `json.load()` 读取
- 数据与 GraphRAG 制度实体名词一致
- 能支撑 Demo B（SoD 冲突）和 Demo C（转岗回收）的演示输入

完成后 @manager 汇报，并附数据文件清单 + 一个数据示例片段。
