# PermiNexus 2.0 — 端到端演示（8 智能体全覆盖）

贯穿 **8 个智能体**的真实可运行端到端演示。所有数据由 Phase 1 交付的真实组件产生，非 mock。

## 快速运行

```bash
cd workspace/demo
python3 demo_orchestrator.py     # 依次运行 Demo B + Demo C + 治理学习闭环
python3 demo_b.py                # Demo B：SoD 冲突阻断
python3 demo_c.py                # Demo C：转岗权限回收
python3 demo_learning.py         # 治理学习闭环
```

---

## Demo 1/B — SoD 冲突阻断（5 智能体）

**场景**：财务部刘工（EMP-004）申请 `APPROVE_PAYMENT`，已持 `MODIFY_SUPPLIER_BANK_ACCOUNT`，触发 SOD-01 硬禁配。

| 环节 | 智能体 | 输出 |
|------|--------|------|
| ① 事件感知 | event-intent | PERMISSION_REQUEST / 刘工 / APPROVE_PAYMENT |
| ② 制度判定 | **policy-brain** | 岗位基线判定"中风险单点审批"（据 FIN_ROLE 基线/L3 数据） |
| ③ 风险评分 | risk-intel | **100 分 / L4 / 直接阻断**，命中 SOD-01 HARD_BLOCK（补齐制度未涵盖的已有权限 SoD 维度） |
| ④ 审批 DAG | approval-orchestrator | **MULTI_APPROVAL_BLOCK** · 72h · TOTP+JIT · 需安全委员会+CISO |
| ⑤ 审计 | audit-verifier | **PASS** · 7 证据块 · 防篡改哈希链 |

> **多智能体价值**：policy-brain（静态制度基线）与 risk-intel（动态已持权限 SoD）**协同**，制度给出基础判定，风险引擎补齐个体上下文，决策维度更完整。

## Demo 2/C — 转岗权限回收（7 智能体）

**场景**：张三（EMP-001）DEV_ROLE → PAY_CORE_ROLE。

| 环节 | 智能体 | 输出 |
|------|--------|------|
| ① 事件感知 | event-intent | TRANSFER / 拆分 REVOKE_OLD+GRANT_NEW（7 天过渡） |
| ② 身份差集 | identity-twin | ADD 3（PAY_WRITE/LEDGER_WRITE/PROD_ADMIN）+ REMOVE 2（REPO_READ/CI_READ） |
| ③ 制度判定 | **policy-brain** | PAY_CORE_ROLE 基线含 PAY_WRITE / L4 高敏 / 高风险并行审批（TOTP 强认证） |
| ④ 风险评分 | risk-intel | 65 分高风险，资源Owner+安全Owner 并行审批 **（与制度交叉印证）** |
| ⑤ 审批 DAG | approval-orchestrator | **PARALLEL** · 48h · JIT |
| ⑥ 权限执行 | execution-agent | **SUCCESS** · 3 项 JIT 授权 → 2026-08-15 到期回收 |
| ⑦ 审计 | audit-verifier | **PASS** · 快照 `[CI_READ,REPO_READ]→[PAY_WRITE,LEDGER_WRITE,PROD_ADMIN]` 一致 |

> **多智能体价值**：policy-brain（制度基线，风险"高"）与 risk-intel（动态评分 65 高风险）**交叉印证**，双重保障决策一致性。

## Demo 3 — 治理学习闭环（2 智能体）

| 环节 | 智能体 | 输出 |
|------|--------|------|
| SoD 风险扫描 | governance-learner | 检出 3 处静态 SoD 冲突（薪酬读写分离等） |
| 审计-学习闭环 | governance-learner + audit | 2 信号 / 8 洞察 / 3 基线建议（REINFORCE_HARD_BLOCK / PROMOTE_STANDARD_BASELINE / STANDARDIZE_JIT）/ 5/5 断言通过 |

> **核心价值**：审计证据（Task 012）反哺治理策略，形成持续自我优化的**闭环**。

---

## 闭环架构（8 智能体全覆盖）

```
事件/申请 ──▶ ① event-intent 感知
                ├─▶ ② identity-twin 身份差集（转岗/变更）
                ├─▶ ③ policy-brain 制度判定（RAG/GraphRAG 基线）
                ├─▶ ④ risk-intel 动态风险+SoD
                ├─▶ ⑤ approval-orchestrator 审批DAG
                ├─▶ ⑥ execution-agent 执行+JIT
                ├─▶ ⑦ audit-verifier 审计+PASS
                └─▶ ⑧ governance-learner 治理学习（反馈基线）
```

## 文件

- `demo_orchestrator.py` 统一入口（3 个 demo 全覆盖 8 智能体）
- `demo_b.py` / `demo_c.py` / `demo_learning.py`
- 各模块源码见 `workspace/{event,identity,risk,approval,execution,audit,learning}/` 及 `tasks/task-permi-003/workspace/`（policy-brain）
