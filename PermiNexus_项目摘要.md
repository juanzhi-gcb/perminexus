# PermiNexus 2.0 — 企业级 Agentic IGA 自主治理中枢（项目摘要）

> 赛道：企业人工智能应用 / 多智能体与 MCP
> 项目类别：身份治理与访问管理（IGA）自动化
> 核心命题：通过多智能体编排，将权限治理从被动的"人提申请→系统审批"升级为**主动的、基于上下文的自主治理闭环**

---

## 一、项目定位与核心价值

**PermiNexus 2.0** 是一个**企业级 Agentic IGA（身份治理与管理）自主治理中枢**。传统 IGA 是中心化、规则堆叠的事后管控；PermiNexus 用**一组彼此协作的企业 Agent** 把"身份感知 → 策略判定 → 风险评审 → 审批编排 → 权限执行 → 审计核验 → 治理学习"整条链路自动化，并以**可追溯、可解释、可审计**的方式运行。

**核心愿景**：让权限治理"自己会想"——感知上下文、理解制度、评估风险、自动决策、闭环审计，同时每个决策都能追溯到具体制度条款与图谱证据。

---

## 二、整体技术架构

```
                 ┌─────────────────────────────────────────────┐
  业务事件/申请   │            PermiNexus 治理中枢                │
  (转岗/申请/       │                                             │
   提权/审计)       │   1️⃣ event-intent    事件与意图感知          │
               │   2️⃣ identity-twin     身份孪生上下文           │
               │   3️⃣ policy-brain      制度策略大脑 (RAG)        │
               │   4️⃣ risk-intel        风险智能评分             │
               │   5️⃣ approval-orch.    审批 DAG 编排            │
               │   6️⃣ execution-agent   权限执行 + JIT           │
               │   7️⃣ audit-verifier    审计与结果核验            │
               │   8️⃣ governance-learner 治理学习                 │
               │                                             │
               │   ⚙ MCP 服务层                                 │
               │    ├─ mcp-feishu    飞书通讯录/消息/审批 MCP    │
               │    ├─ mcp-policy-rag GraphRAG 制度图谱 RAG MCP │
               │    └─ Higress API 网关 (key-auth 鉴权)          │
               └────────────────────┬────────────────────────┘
                                    │
                     ┌──────────────┴─────────────┐
                     ▼                             ▼
              ┌──────────────┐            ┌──────────────────┐
              │ 飞书开放平台    │            │ GraphRAG 制度图谱  │
              │ (组织/消息/审批)│            │ (角色/权限/规则/SoD)│
              └──────────────┘            └──────────────────┘
```

---

## 三、8 个企业 Agent（Worker）架构

| # | Worker（系统名） | 中文角色 | 职责 |
|---|-----------------|---------|------|
| 1 | `event-intent` | 事件与意图感知 | 感知业务事件（转岗/申请/离职），解析为结构化治理任务（target/action/resource/context） |
| 2 | `identity-twin` | 身份孪生 | 构建身份上下文，计算"应有 vs 现有权限"差集，输出新增/保留/降级/回收建议 |
| 3 | `policy-brain` | 制度策略大脑 | 基于制度知识图谱检索制度依据，对权限申请做**合规判定**（本项目的 RAG 核心） |
| 4 | `risk-intel` | 风险智能 | 0-100 动态风险评分（规则优先+可解释）、SoD 冲突路径检测 |
| 5 | `approval-orchestrator` | 审批编排 | 按风险分与组织关系生成快车道/单点/并行审批 DAG 与 SLA |
| 6 | `execution-agent` | 权限执行 | 权限原子变更、JIT 临时授权、幂等批次、TOTP 高危认证、回滚快照 |
| 7 | `audit-verifier` | 审计核验 | 核验执行结果、构建审计证据包（审批凭证/快照/Hash）、绑定 TraceID |
| 8 | `governance-learner` | 治理学习 | 挖掘高频低风险模式/闲置权限/审批瓶颈，提出治理基线建议 |

**协作闭环**：`PERCEIVE(event-intent) → UNDERSTAND(identity-twin) → REASON(policy-brain+risk-intel) → GOVERN(approval-orchestrator) → ACT(execution-agent) → VERIFY(audit-verifier) → LEARN(governance-learner)`

---

## 四、技术栈与具体技术

### 4.1 基础设施与运行环境
- **运行时**：Kubernetes (k8s) 上的容器化 Agent；每个 Worker 一个独立容器，`copaw` 运行时
- **Agent 模型**：8 个 Worker 全部使用 `deepseek-v4-pro`（平台 AI 网关 `aigw-local.hiclaw.io:8080` 提供 LLM 服务）
- **编排**：Manager（管家）Agent 负责 Worker 生命周期管理、任务分解、协同
- **通信与协作**：Matrix 房间（worker 专属 room / 项目管理 room），@mention 协议 + 心跳

### 4.2 核心中间件：三大"真实可运行"技术

**① MCP（Model Context Protocol）— 工具接入标准**
- 通过 **Higress 网关**（`172.18.0.3:8001` console / `:8080` gateway）接入 MCP Server
- 采用 **OPEN_API（REST-to-MCP）模式**：把 REST 服务封装为标准 MCP 工具
- **key-auth（consumer 鉴权）**：每个 Worker 一个 gateway key，MCP Server 通过 `allowedConsumers` 控制访问权限
- 已上线两个 MCP Server：
  - `mcp-feishu`：飞书通讯录/部门/消息工具（4 个工具）
  - `mcp-policy-rag`：GraphRAG 制度图谱查询（2 个工具）
- 所有 8 个 Worker 均已授权，可通过 `mcporter` CLI 调用

**② RAG（GraphRAG 制度知识图谱）— 制度大脑**
- 用 **GraphRAG** 把 7 大制度文档构建为**知识图谱**：12 角色 / 26 权限 / 18 规则 / 7 政策 / 6 SoD 约束 / 4 数据密级 / 80 关系 / 20 社区报告
- 图谱实体类型针对 IGA 定制：`role / permission / data_level / constraint / policy / rule`
- **global_search 全局多跳推理**：可回答"哪些权限组合构成 SoD 冲突"等跨实体复杂问题，每条结论带 `[Data: Reports(N)]` 图谱引用（可追溯）
- **关键突破**：平台网关只有 LLM、无 embedding 端点。通过**自定义 OpenAI 兼容转换代理**（把 GraphRAG 的 `response_format=json_schema` 转成网关支持的 `json_object`），让 GraphRAG **仅凭 LLM 即可构建图谱 + 生成社区报告 + 全局推理**，绕开了 embedding 硬依赖（limited：local_search 需 embedding 不可用，global_search 完整可用）
- 通过 `policy_rag_api.py` 常驻加载图谱（0.1s），提供 `query_policy` / `list_policy_areas` 工具

**③ Skill — Worker 能力封装**
- 为各 Worker 配置专属 Skill（权限差集计算、风险评分、SoD 检测、审批 DAG、审计包等）
- Manager 侧能力用管理 Skill：worker-management / task-management / file-sync-management / mcp-server-management 等

### 4.3 双通道制度知识（方案 A + 方案 B）
- **方案 A（在线动态推理）**：`mcp-policy-rag` MCP Server —— 实时调用 GraphRAG 图谱进行制度推理，返回可追溯依据（带 Reports 引用），适合复杂决策
- **方案 B（离线知识库）**：GraphRAG 产出的 20 份结构化社区报告整理为 `policy_knowledge_base.md`（78KB），推送到 MinIO 供 Worker 秒级本地检索，适合快速参照

---

## 五、项目关键决策与经验

| 决策点 | 选择 | 原因 |
|--------|------|------|
| Worker 数量 | **8 个独立 Agent**（非聚合） | 匹配 PermiNexus 治理链路，各 Agent 职责单一清晰 |
| 命名 | 英文系统名 + 中文角色名 | 平台 Worker 名仅允许 `[a-z0-9-]`，不支持中文 |
| MCP 模式 | OPEN_API（REST-to-MCP） | proxy 模式 `rawConfigurations` 存储异常；REST 封装稳定可用 |
| GraphRAG 无 embedding | 转换代理（json_schema→json_object）+ global_search | 网关仅 deepseek-v4-pro，无 embedding；纯 LLM 也能跑通图谱+全局推理 |
| RAG 可用性 | **常驻图谱 + 并发 OpenAI 代理** | CLI 冷启动慢且不稳定；Python API 预加载 + httpx 并发代理后稳定 |

---

## 六、已完成 / 进行中 / 待推进

### ✅ 已完成
- 8 个独立 Worker 创建（deepseek-v4-pro）
- 飞书 MCP（mcp-feishu）完整打通：REST 适配 → 网关 → 8 Worker 均可调用
- **GraphRAG 制度知识图谱完整建成**（图谱 + 20 社区报告 + global_search 推理验证）
- **方案 A + B 落地**：mcp-policy-rag RAG MCP Server 上线 + 社区报告知识库推送 MinIO
- policy-brain 已授权并收到 task-permi-003 任务

### 🔄 进行中
- **policy-brain**：加载制度知识，实现"权限变更合规判定"（方案 A+B 的首个消费方）
- 后续 8 个 Worker 各自 Skill 与任务串接

### 📋 待推进（未来迭代）
- 剩余 Worker 任务（身份差集、风险评分、审批 DAG、执行、审计、治理学习）
- 飞书审批 API 深度对接（当前审批接口受飞书应用设置限制）
- local_search 向量语义检索（需平台提供 embedding，属硬约束）

---

## 七、演示亮点（可落到 Demo）
1. **制度大脑**：`query_policy("PAY_CORE_ROLE 申请 PAY_WRITE 的风险与审批要求")` → 返回风险分析 + 审批路径 + `[Data: Reports(N)]` 可追溯依据
2. **SoD 冲突阻断**：图谱推理出 6 条 SoD 规则（改供应商账户+支付、建供应商+付款、支付执行+审批、薪资读写、权限授予+审批、生产库写+审计）
3. **MCP 企业工具**：Worker 通过网关真实调用飞书通讯录/消息，实现组织上下文感知
4. **自主治理闭环**：事件→意图→策略→风险→审批→执行→审计→学习的完整多 Agent 编排

---

*本文档由 Manager（管家）Agent 整理自项目实际运行记录，反映 PermiNexus 2.0 项目当前真实技术状态。*
