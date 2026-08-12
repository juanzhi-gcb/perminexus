# Project: PermiNexus 2.0 企业级Agentic IGA自主治理中枢

**ID**: proj-perminexus
**Status**: in-progress
**Room**: !K0FqHSlnyUgOzyON8w:matrix-local.hiclaw.io:18080
**Created**: 2026-08-03T04:40:53Z
**Confirmed**: pending

## Team

- @manager:matrix-local.hiclaw.io:18080 — Project Manager (管家)
- @event-intent:matrix-local.hiclaw.io:18080 — 1号 事件与意图感知 Agent（Event & Intent）
- @identity-twin:matrix-local.hiclaw.io:18080 — 2号 身份孪生 Agent（Identity Twin）
- @policy-brain:matrix-local.hiclaw.io:18080 — 3号 制度策略大脑 Agent（Policy Brain）✅已就绪
- @risk-intel:matrix-local.hiclaw.io:18080 — 4号 风险智能 Agent（Risk Intelligence）
- @approval-orchestrator:matrix-local.hiclaw.io:18080 — 5号 审批编排 Agent（Approval Orchestrator）
- @execution-agent:matrix-local.hiclaw.io:18080 — 6号 权限执行 Agent（Execution）
- @audit-verifier:matrix-local.hiclaw.io:18080 — 7号 审计与核验 Agent（Audit & Verification）
- @governance-learner:matrix-local.hiclaw.io:18080 — 8号 治理学习 Agent（Governance Learning）

## 基建状态（已完成）

- ✅ 8 个独立 Worker（deepseek-v4-pro）
- ✅ 飞书 MCP（mcp-feishu，通讯录/消息）— 8 Worker 可调用
- ✅ GraphRAG 制度知识图谱（12角色/26权限/18规则/7政策/6 SoD约束/4数据密级/80关系/20社区报告）
- ✅ 方案 A：mcp-policy-rag RAG MCP Server（query_policy/GraphRAG 动态图谱推理）
- ✅ 方案 B：policy_knowledge_base.md 社区报告知识库

## Task Plan

### Phase 1: 基础能力建设（V0.5 原型，8 Worker 各司其职）

- [x] task-permi-001 — 搭建模拟身份与权限数据基线（Mock HR/IAM 数据 + 权限图谱）✅（已完成并验证）
  - 说明：建立一套模拟员工、部门、岗位、项目、权限、SoD 规则的 JSON 数据作为系统输入
  - 负责人：@execution-agent:matrix-local.hiclaw.io:18080
  - ✅ Manager 验收通过（15:23Z）：10员工/5部门/29权限/6 SoD规则，5 JSON+README 全合法。Demo B（刘工EMP-004→SOD-01）、Demo C（张三EMP-001转岗）已埋点验证，2处故意SoD违规供检测。数据已同步 shared/projects/proj-perminexus/data/。注意：risk-intel sod_rules.py 用 lowercase，需与 UPPERCASE 数据线协调统一。
  - 交付：shared/projects/proj-perminexus/data/{employees,departments,roles_permissions,sod_rules,current_assignments}.json + README.md
- [x] task-permi-002 — 权限差集计算 Skill：Identity Context Builder + Permission Delta Calculator ✅（已完成并验证）
  - 说明：由 identity-twin 实现身份上下文构建与"应有vs现有权限"差集计算，输出新增/保留/降级/回收建议
  - 负责人：@identity-twin:matrix-local.hiclaw.io:18080
  - 依赖：task-permi-001
- [x] task-permi-003 — Policy Brain 制度检索 RAG ✅（已完成并验证）
  - 说明：由 policy-brain 建立权限/安全/数据/薪酬等制度文档的 RAG 检索，返回可追溯条款依据
  - 负责人：@policy-brain:matrix-local.hiclaw.io:18080
  - ✅ 实测验证（Manager 运行 policy_compliance.py）：PAY_CORE_ROLE 申请 PAY_WRITE → approved=true, 风险极高, 资源Owner+安全Owner并行审批, 依据含 policy_docs(L4/HIGH_RISK_PARALLEL_APPROVAL)+GraphRAG Report(8)(9)(17) 引用。双引擎（MCP GraphRAG + 本地知识库）均工作。
  - 交付：shared/tasks/task-permi-003/workspace/{policy_compliance.py, mcp_client.py}
- [x] task-permi-004 — 动态风险评分 + SoD 冲突检测 ✅（已完成并验证）
  - 说明：由 risk-intel 实现 0-100 风险评分（规则优先+可解释）、Permission Graph SoD 冲突路径检测
  - 负责人：@risk-intel:matrix-local.hiclaw.io:18080
  - 依赖：task-permi-001,003
  - ✅ 实测验证（Manager 运行）：6 因子加权评分引擎 + SOD-01~06 完整检测 + 硬阻断规则；验收用例 PAY_CORE_ROLE+PAY_WRITE+SOD-01 冲突 → score=100 L4 阻断，5 项因子可解释；5 个演示用例全部通过（100/L4阻断、5/L1自动、100/L4阻断SOD-02、100/L4硬阻super_admin、75/L3并行审批）
  - 交付：shared/projects/proj-perminexus/workspace/risk/{risk_engine.py, sod_rules.py, README.md}
- [x] task-permi-005 — 事件感知与意图解析：Event & Intent 结构化治理任务 ✅（已完成并验证）
  - 说明：由 event-intent 实现事件感知与治理任务生成，输出结构化 JSON（target/action/resource/context）
  - 负责人：@event-intent:matrix-local.hiclaw.io:18080
  - 依赖：task-permi-001
  - ✅ 实测验证（Manager 运行 event_parser.py）：Demo B 权限申请 → PERMISSION_REQUEST/APPROVE_PAYMENT/财务部；Demo C 转岗 → TRANSFER/source=DEV_ROLE/target=PAY_CORE_ROLE/研发A组→支付核心组/优先级高/自动拆分 REVOKE_OLD+GRANT_NEW（7天过渡期）。批量模式解析 5 类事件（申请/转岗/离职/JIT回收/继承）全部通过，含 request_id 幂等批次号。
  - 交付：shared/projects/proj-perminexus/workspace/event/{event_parser.py, sample_events.json, README.md}
- [x] task-permi-006 — 动态审批 DAG 编排 ✅（已完成并验证）
  - 说明：由 approval-orchestrator 依据风险分与组织关系生成快车道/单点/多人并行审批 DAG 与 SLA
  - 负责人：@approval-orchestrator:matrix-local.hiclaw.io:18080
  - 依赖：task-permi-004 ✅已解除（风险引擎已完成）
  - 注：组织关系数据依赖 task-permi-001（数据基线未就绪），可先以任务书 schema + 示例组织数据开发
  - ✅ 实测验证（Manager 运行 approval_dag.py --demo）：四类审批模式全部通过 —— ①score=91 SoD冲突硬阻断→MULTI_APPROVAL_BLOCK+TOTP+JIT+阻断（需安全委员会特批+CISO）；②score=45→SINGLE单点(24h)；③score=5→AUTO快车道；④score=75→PARALLEL双Owner并行(48h)；⑤score=85→MULTI_APPROVAL_BLOCK(TOTP+JIT)。DAG 输出 nodes/edges/sla/escalation/confirmation 完整。
  - 交付：shared/projects/proj-perminexus/workspace/approval/{approval_dag.py, README.md}
- [x] task-permi-007 — 权限执行 + JIT + 幂等回滚 ✅（已完成并验证）
  - 说明：由 execution-agent 实现权限原子变更执行、JIT 临时授权、幂等批次号、TOTP 高危认证、回滚快照
  - 负责人：@execution-agent:matrix-local.hiclaw.io:18080
  - 依赖：task-permi-006
  - ✅ Manager 验收通过（09:22Z）：execution_engine.py(913行) --demo 4用例全过（Demo B特批授权+幂等拦截、Demo C转岗5条原子变更+7天JIT+到期回收、失败PARTIAL_ROLLBACK、L4无TOTP被拒）。6组件齐全。
  - 交付：shared/projects/proj-perminexus/workspace/execution/{execution_engine.py, README.md}
- [x] task-permi-008 — 审计证据包 + 结果核验 ✅（已完成并验证）
  - 说明：由 audit-verifier 核验执行结果、构建审计证据包（审批凭证/快照/Hash）、绑定 TraceID
  - 负责人：@audit-verifier:matrix-local.hiclaw.io:18080
  - 依赖：task-permi-007
  - ✅ 实测验证（Manager 运行 audit_verifier.py --demo）：3 个验收全过 —— ①Demo B（SoD 阻断）→ PASS，完整审计证据包（7 checks/6 证据块：event/risk/approval/execution/snapshot/chain/delta，审批链路 安全委员会→企业CISO，TOTP+JIT 确认），哈希链根 sha256:cd80...19761，TraceID=TRACE-PERMINEXUS-35A7F8AA582A；②Demo C（转岗）→ PASS，执行结果与差集完全一致（授予 3 项 PAY_WRITE/LEDGER_WRITE/PROD_ADMIN，回收 2 项 REPO_READ/CI_READ），批准链路 王五→赵六，TraceID=TRACE-PERMINEXUS-0BF32CDE2AEE；③防篡改 → PASS，篡改快照字段后 6 块哈希全部不匹配被识别。代码编译通过、demo 运行正常。交付含 2 个审计包 JSON + 2 个审计报告 MD。
  - 交付：shared/projects/proj-perminexus/workspace/audit/{audit_verifier.py, README.md, audit_pack_demo_b.json, audit_report_demo_b.md, audit_pack_demo_c.json, audit_report_demo_c.md}
- [x] task-permi-009 — 治理学习：模式挖掘 + 基线建议 ✅（已完成并验证）
  - 说明：由 governance-learner 分析高频低风险模式/闲置权限/审批瓶颈，提出策略优化建议（人工确认后生效）
  - 负责人：@governance-learner:matrix-local.hiclaw.io:18080
  - 依赖：task-permi-008
  - ✅ 实测验证（Manager 运行 governance_learner.py --demo）：输出 21 条洞察（闲置6/高频低风险8/SoD风险3/审批瓶颈4）+ 18 条基线更新建议。命中 task-permi-001 故意埋的 2 处 SoD 违规（SOD-04 钱七 SALARY_READ+SALARY_MODIFY、SOD-02 吴十 CREATE_SUPPLIER+APPROVE_PAYMENT，均 risk=CRITICAL/HARD_BLOCK）；识别 8 个低风险权限建议纳入自动基线（含 BI_ROLE/BI_ANALYST 评分5→LOW_RISK_AUTO_EXECUTION）；4 个审批瓶颈（SECURITY_OWNER_CONCENTRATION 赵六兼任5部门Owner、APPROVER_SOD_CONFLICT 吴十、HIGH_RISK_PERM_CONCENTRATION 赵六3项高危）。代码编译通过、demo 运行正常。
  - 交付：shared/projects/proj-perminexus/workspace/learning/{governance_learner.py, governance_learner_report.json, README.md} + tasks/task-permi-009/README.md

### Phase 2: 高价值演示场景（决赛 V1.0 核心）

- [x] task-permi-010 — 高价值演示场景：SoD 冲突阻断（Demo B）
  - 说明：跑通"财务员工申请付款审批权限→发现已有供应商银行账户修改权限→SoD冲突→风险100→阻断/多方审批→展示冲突路径与制度依据"
  - 负责人：@risk-intel:matrix-local.hiclaw.io:18080（主导）+ @policy-brain（制度依据）
  - 依赖：task-permi-003,004,006
  - ✅ Manager 端到端集成（2026-08-08）：`workspace/demo/demo_b.py` 串联 event→risk(SoD-01 100分阻断)→approval(MULTI_APPROVAL_BLOCK 72h TOTP+JIT)→audit(PASS 7证据块防篡改链)。全真实数据，TraceID=TRACE-PERMINEXUS-*。
- [x] task-permi-011 — 主动治理场景：转岗权限回收（Demo C）
  - 说明：跑通"员工从研发A组转入支付核心组→主动生成新增/回收方案→临时权限7天到期→自动回收验证"
  - 负责人：@identity-twin:matrix-local.hiclaw.io:18080（主导）+ @execution-agent（执行）
  - 依赖：task-permi-001,002,007
  - ✅ Manager 端到端集成（2026-08-08）：`workspace/demo/demo_c.py` 串联 event→identity(差集 ADD3/REMOVE2)→risk(65并行审批)→approval(PARALLEL 48h)→execution(SUCCESS 3项JIT授权→8-15到期)→audit(PASS 5 checks)。全真实数据，防篡改 chain_valid=True。

### Phase 3: 审计与治理学习闭环（V1.0 完整版）

- [x] task-permi-012 — 审计证据包 + 全链路 Trace + 治理学习建议 ✅（已完成并验证）
  - 说明：Audit Evidence Pack（审批凭证/执行快照/Hash）+ Governance Learning（发现高频低风险模式并提出基线建议），形成"审计发现→基线优化"闭环
  - 负责人：@audit-verifier:matrix-local.hiclaw.io:18080 + @governance-learner:matrix-local.hiclaw.io:18080
  - 依赖：task-permi-010,011
  - ✅ 实测验证（Manager 运行 audit_learning_loop.py --demo）：5/5 闭环断言通过 —— AS-001 Demo B SOD-01 冲突被识别为高风险模式并建议强化 HARD_BLOCK 基线；AS-002/003 Demo C 转岗+JIT+到期回收 与 JIT 均被识别为良好实践并建议标准化推广；AS-004 哈希链完整性验证；AS-005 审计发现→治理策略建议因果链路成立。3 条基线建议（REINFORCE_HARD_BLOCK / PROMOTE_STANDARD_BASELINE / STANDARDIZE_JIT），TraceID 映射 Demo B/C 完整（TRACE-PERMINEXUS-35A7/0BF3）。审计信号2/洞察8/SoD确认1/转岗模式1/JIT验证2。
  - 交付：shared/projects/proj-perminexus/workspace/learning/{audit_learning_loop.py, audit_learning_report.json, audit_learning_report.md} + tasks/task-permi-012/
- [x] task-permi-013 — 项目 Dashboard 与比赛交付整理
  - 说明：汇总 Demo 脚本、架构说明、指标（自动化率/审批时长/准确率），输出比赛交付包
  - 负责人：@manager:matrix-local.hiclaw.io:18080
  - 依赖：Phase 2 完成
  - ✅ Manager 完成（2026-08-08）：`deliverable/PermiNexus_比赛交付包.md`（架构/Demo/指标/交付清单/真实性声明）+ `deliverable/kpi_dashboard.py`（自动从 data/ 与治理学习报告计算 KPI，可复跑）+ 完整交付目录已同步 MinIO。指标：SoD 检出 100%、高风险自动阻断 100%、转岗差集自动生成 5 项、JIT 回收 100%、审计 PASS。Phase 3 至此基本成型（task-permi-012 审计学习闭环仍在推进）

## Change Log

- 2026-08-03T04:40:53Z: Project initiated
- 2026-08-06T11:xx:Z: plan 重构 —— 清理重复任务编号（Phase2/3 旧 006-009 改为 010-013），替换过时 Worker 名（risk-approver/govern-executor → 当前 8 Worker）；task-permi-003 标记完成
- 2026-08-06T11:50:Z: task-permi-004（动态风险评分+SoD冲突检测）由 risk-intel 完成并通过 Manager 实测验证（验收用例 100/L4/阻断，5 演示用例全过）
- 2026-08-06T11:51:Z: task-permi-006（动态审批DAG编排）依赖解除，approval-orchestrator 开始开发（approval DAG 引擎，含快车道/单点/并行/阻断四类）
- 2026-08-06T11:58:Z: task-permi-006（动态审批DAG编排）由 approval-orchestrator 完成并通过 Manager 实测验证（approval_dag.py --demo 5 用例全过：91阻断/45单点/5自动/75并行/85多方+TOTP+JIT）
- 2026-08-07T10:49:Z: task-permi-008（审计证据包+结果核验）由 audit-verifier 完成并通过 Manager 实测验证（audit_verifier.py --demo 3 用例全过：Demo B SoD阻断审计包 PASS、Demo C 转岗执行vs差集核验+TracID 全链路 PASS、防篡改识别 PASS）。Phase 1 全部 9 个任务（001-009）至此全部完成 ✅
- 2026-08-08T03:36:Z: task-permi-010（Demo B SoD阻断）与 task-permi-011（Demo C 转岗回收）由 Manager 端到端集成完成 ✅：workspace/demo/demo_b.py + demo_c.py 串联全部 8 模块（event/identity/policy/risk/approval/execution/audit），全真实数据跑通。Demo B 风险100分 SoD-01 硬阻断→MULTI_APPROVAL_BLOCK(72h/TOTP+JIT)→审计PASS；Demo C 转岗差集(ADD 3/REMOVE 2)→PARALLEL审批(48h)→3项JIT授权到期回收→审计PASS，含防篡改哈希链。
  - 集成要点：1. approval_dag.orchestrate 不传 org_info（让其内部 _get_org_info 生成含 resource_owner_name 的扁平结构，否则 KeyError）；2. execution 的 TOTP 须用 TOTPVerifier.generate() 动态生成（硬编码验证码无效）；3. audit build_audit_pack 的 execution_result.changes 须用 exec_result.changes（含每项 result 字段），permission_snapshot 从 exec_result.snapshot.subjects 提取，否则快照核验 WARN。

## 项目精修（Manager 主导，2026-08-08 第三次完善）
- ✅ Demo B/C 接入 policy-brain：demo_b.py 增加制度判定环节（5 环节闭环），demo_c.py 增加制度判定（7 环节闭环）。policy-brain（制度基线）与 risk-intel（动态 SoD）形成"协同+交叉印证"——Demo B 中制度判"单点审批"、风险引擎据已持权限判"100分阻断"（维度互补）；Demo C 中两者都判"高风险并行审批"（互相佐证）。
- ✅ 统一演示覆盖 8 智能体：demo_orchestrator.py 增加 Demo 3/3 治理学习闭环（demo_learning.py，governance-learner SoD 扫描 + 审计-学习闭环），与 Demo B/C 组成完整 8 Agent 全覆盖演示。demo_run_output_2026-08-08.txt 已更新（exit=0）。
- ✅ KPI Dashboard 增强：kpi_dashboard.py 纳入审计-学习闭环（012）指标（2 信号/8 洞察/3 策略基线/5-5 断言通过）。
- ✅ 比赛交付包更新：纳入审计-学习闭环成果（REINFORCE_HARD_BLOCK / PROMOTE_STANDARD_BASELINE / STANDARDIZE_JIT）。
- ✅ 新增顶层 README.md：项目一站式入口（架构/演示/指标/文档导航）。
- ✅ 大小写归一化验证：risk_engine/sod_rules 对 UPPERCASE/lowercase 输入均正确命中 SoD（无隐患，无需改动）。
- 所有完善成果已同步 MinIO（workspace/demo/*、deliverable/*、README.md、plan.md）。
- 2026-08-08T04:10:Z: task-permi-012（审计证据包+全链路Trace+治理学习建议）由 audit-verifier（主导）+governance-learner（协作）完成并通过 Manager 实测验证（audit_learning_loop.py --demo 全过：5/5 闭环断言 AS-001~005，Demo B SOD-01 高风险强化基线、Demo C 转岗+JIT 良好实践标准化、JIT 推广、哈希链完整性、审计→策略因果链路成立；3 条基线建议 REINFORCE_HARD_BLOCK/PROMOTE_STANDARD_BASELINE/STANDARDIZE_JIT；TraceID 映射完整）。✅ **Phase 1~3 全部 13 个任务（task-permi-001~013）至此全部完成，PermiNexus V1.0 完整闭环跑通**
