# PermiNexus 2.0 — 企业级 Agentic IGA 自主治理中枢

> **赛道**：企业人工智能应用 / 多智能体与 MCP
> **状态**：✅ V1.0 完整交付（Phase 1-3，13 任务全部完成，全部真实可运行）

## 一句话
用 **8 个相互协作的企业智能体**，把权限治理升级为 **感知 → 理解 → 判定 → 审批 → 执行 → 审计 → 学习** 的主动、上下文驱动闭环，全程可追溯、可解释、可审计。

## 快速开始：一键演示（8 智能体全覆盖）

```bash
cd workspace/demo
python3 demo_orchestrator.py
# 依次运行：
#   Demo 1/3  SoD 冲突阻断（event/policy/risk/approval/audit）
#   Demo 2/3  转岗权限回收（event/identity/policy/risk/approval/execution/audit）
#   Demo 3/3  治理学习闭环（governance-learner + audit-learning 反馈）
```

运行后每个 Demo 都会产出**真实的审计 PASS** 与可追溯证据链。

## 指标仪表盘（可复跑）

```bash
cd deliverable
python3 kpi_dashboard.py          # 自动从 data/ + 模块报告计算全部 KPI
python3 kpi_dashboard.py --json   # JSON 输出
```

## 8 智能体架构

| # | 智能体 | 职责 | 交付 |
|---|--------|------|------|
| 1 | **event-intent** | 事件与意图感知 | `workspace/event/event_parser.py` |
| 2 | **identity-twin** | 身份孪生 / 权限差集 | `workspace/identity/permission_delta.py` |
| 3 | **policy-brain** | 制度策略大脑（RAG/GraphRAG） | `tasks/task-permi-003/workspace/policy_compliance.py` |
| 4 | **risk-intel** | 动态风险评分 + SoD | `workspace/risk/risk_engine.py` |
| 5 | **approval-orchestrator** | 审批 DAG 编排 | `workspace/approval/approval_dag.py` |
| 6 | **execution-agent** | 权限执行 + JIT + 回滚 | `workspace/execution/execution_engine.py` |
| 7 | **audit-verifier** | 审计证据包 + 哈希链 | `workspace/audit/audit_verifier.py` |
| 8 | **governance-learner** | 治理学习 + 基线优化 | `workspace/learning/governance_learner.py` |

## 真实技术栈亮点
- **MCP**：`mcp-feishu`（飞书通讯录/消息/审批）、`mcp-policy-rag`（策略查询），经 Higress key-auth 鉴权
- **GraphRAG**：制度图谱（12 角色/26 权限/18 规则/7 政策/6 SoD/80 关系/20 社区报告），可追溯推理
- **审批 DAG**：动态编排（AUTO/SINGLE/PARALLEL/MULTI）+ Mermaid 可视化
- **审计链**：SHA-256 哈希链 + TraceID 全链路追踪 + 防篡改识别

## 关键指标摘要
| 类别 | 数值 |
|------|------|
| 数据规模 | 10 员工 / 5 部门 / 6 角色 / 29 权限 / 6 SoD |
| SoD 检出 | 100%（SOD-01 硬阻断正确触发） |
| 高风险自动阻断 | 100%（Demo B score=100） |
| 转岗差集自动生成 | 5 项（ADD 3 + REMOVE 2） |
| JIT 回收 | 100%（3 项 7 天自动到期） |
| 审计核验 | PASS（Demo B 7 检查 / Demo C 5 检查） |
| 治理学习 | 21 洞察 / 18 基线 / 12 闭环：5/5 断言通过 |

## 目录速览
- `data/` — 组织/岗位/权限/SoD 数据（5 JSON）
- `workspace/{event,identity,risk,approval,execution,audit,learning}/` — 7 大能力引擎
- `workspace/demo/` — 端到端演示（8 智能体全覆盖）
- `workspace/learning/audit_learning_loop.py` — 审计-学习闭环（task-permi-012）
- `tasks/task-permi-003/` — policy-brain 双引擎合规判定
- `deliverable/` — 比赛交付包 + KPI Dashboard
- `policy-knowledge/` — 治理知识库（GraphRAG 社区报告方案 B）
- `plan.md` — 完整项目计划与变更记录
- `PermiNexus_项目摘要.md` — 项目定位与架构详解

## 文档
- 📄 [比赛交付包](deliverable/PermiNexus_比赛交付包.md)
- 📄 [项目摘要](PermiNexus_项目摘要.md)
- 🎬 [演示说明](workspace/demo/demo_README.md)
- 📊 [KPI Dashboard](deliverable/kpi_dashboard.py)
