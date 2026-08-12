# task-permi-004 — 动态风险评分 + SoD 冲突检测

**负责人**：risk-intel
**目标**：实现 0-100 动态风险评分引擎（规则优先 + 可解释）+ 权限图谱 SoD 冲突路径检测。

## 背景与可用资源
- **制度图谱已就绪**：GraphRAG 制度知识图谱含 6 条 SoD 约束（SOD-01~06）、数据密级（L1-L4）、风险政策。你可通过 MCP **mcp-policy-rag**（工具 `query_policy`）查询制度依据。
- **制度知识库**：policy-brain 已完成（task-permi-003），你可能获授权调用 `mcp-policy-rag`。
- **数据来源**：模拟数据基线在 `shared/projects/proj-perminexus/data/`（task-permi-001 正在由 execution-agent 生成，若未就绪可先以任务书定义的 schema 设计，或用示例数据开发）。

## 任务内容

### 1. 风险评分引擎（0-100）
输入：一个权限申请（角色/目标权限/数据密级/申请者信息）。
按制度政策（PERMISSION_CHANGE_POLICY）的四级风险区间输出：
- 低风险 0-29 → 自动执行
- 中风险 30-59 → 单点审批
- 高风险 60-79 → 资源Owner + 安全Owner 并行审批
- 关键风险 80-100 → 多方审批 + TOTP + JIT（或直接阻断）

评分要素（可解释）：
- 数据密级（L1-L4 权重递增）
- 权限敏感度（是否高危权限如 PROD_ADMIN/PAY_WRITE）
- 是否涉及 SoD 冲突（冲突 → 强制高/关键风险）
- 申请者角色原有的权限集中度（攻击面）
- 风险因子可逐项解释（输出每一项的加分理由）

### 2. SoD 冲突路径检测
- 对照 SOD-01~06 规则，检测目标权限与申请者**已有权限**是否构成冲突。
- 输出：冲突的权限对、命中的 SOD 规则编号（如 SOD-01）、冲突描述、处置建议（阻断/升级多方审批）。
- 支持从数据基线 current_assignments.json 读取"已有权限"。

### 3. 可解释输出
每个判定返回：`{score: N, risk_level, decision_type, reasons: [{factor, score, reason}], sod_conflicts: [{pair, rule, desc, action}]}`

## 交付
输出到 `shared/projects/proj-perminexus/workspace/risk/`：
- `risk_engine.py` —— 风险评分 + SoD 检测主程序（可 CLI 运行，输入 JSON 输出判定）
- `sod_rules.py` 或内嵌 —— SOD-01~06 规则定义
- `README.md` —— 引擎用法 + 一个完整判定示例

## 验收
- 能对 `{role: PAY_CORE_ROLE, perm: PAY_WRITE, existing: [MODIFY_SUPPLIER_BANK_ACCOUNT, ...]}` 正确触发 SoD 冲突检测并给出风险评分（应≥80 关键风险）
- 能解释每一项评分因子的来源

完成后 @manager 汇报，附代码 + 演示判定输出。
