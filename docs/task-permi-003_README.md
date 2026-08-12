# task-permi-003 — Policy Brain 制度检索 RAG（实现版）

**负责人**：policy-brain
**目标**：基于已就绪的制度知识（方案 A+B）实现"权限变更合规判定"，返回可追溯的制度依据。

## 已就绪的知识资源

### 方案 A：RAG MCP Server（在线动态推理，可追溯）
- 你是 MCP server **mcp-policy-rag** 的授权调用方（已通过 hiclaw apply 配置）。
- 通过 mcporter 调用以下工具（需先 file-sync 获取新的 mcporter 配置）：
  - **query_policy(query)**：对制度问题做 GraphRAG 全局图谱推理，返回**带 [Data: Reports(N)] 引用的制度依据**。用于判定权限申请合规性、SoD 冲突、数据定级、审批要求、最小权限、JIT 等。
    - 示例：`query_policy("PAY_CORE_ROLE 申请 PAY_WRITE 是否需要审批，风险如何？")`
  - **list_policy_areas()**：列出制度图谱中的治理领域（20 个），用于了解制度全貌。
- MCP 端点：`http://aigw-local.hiclaw.io:8080/mcp-servers/mcp-policy-rag/mcp`（Bearer key 已授权）

### 方案 B：社区报告知识库（结构化，秒级本地检索）
- 文件：`shared/projects/proj-perminexus/policy-knowledge/policy_knowledge_base.md`（78KB，20 个治理领域的 GraphRAG 社区报告）
- 也包含原始制度文档 `policy_docs.md`（7 大制度）
- file-sync 后加载为本地知识，快速检索。

## 你的任务
1. file-sync 获取最新配置与知识库文件。
2. 用 mcporter 验证 mcp-policy-rag 可用（tool list 应看到 query_policy、list_policy_areas）。
3. 加载方案 B 知识库为本地制度知识。
4. 实现一个 **"权限变更合规判定" 能力**：输入 (角色/申请人, 目标权限, 场景)，输出：
   - **合规判定**：允许(自动/单点审批/并行审批) 或 拒绝(SoD冲突/超最小权限等)
   - **制度依据**：引用具体规则(如 SOD-03, PERMISSION_CHANGE_POLICY, L4_LEAST_PRIVILEGE)、数据等级、审批流程
   - **可追溯**：给出图谱 Reports 引用或知识库出处
5. 判定逻辑优先调用方案 A 的 query_policy 获取动态图谱推理；方案 B 作为快速本地参照。

## 验收标准
- 能对一个给定的权限申请返回**合规判定 + 制度依据 + 引用来源**。
- 演示场景：`PAY_CORE_ROLE 申请 PAY_WRITE` → 应能判定风险等级、触发审批路径或 SoD 冲突检查。
