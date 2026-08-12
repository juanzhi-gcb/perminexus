# PermiNexus 动态审批 DAG 编排引擎

**组件**：Approval DAG Orchestrator  
**任务**：task-permi-006  
**版本**：v1.0

## 概述

审批编排引擎是 PermiNexus 治理中枢的审批流程决策模块，依据风险评分（来自 risk-intel）+ 组织关系，动态生成审批 DAG（有向无环图），覆盖四种审批模式：

| 审批类型 | 风险等级 | 评分范围 | SLA | 流程 |
|---------|---------|---------|-----|------|
| **AUTO** | L1 低风险 | 0-29 | N/A | 系统自动通过，事后通知 |
| **SINGLE** | L2 中风险 | 30-59 | 24h | 资源Owner 单点审批 |
| **PARALLEL** | L3 高风险 | 60-79 | 48h | 资源Owner + 安全Owner 并行审批 |
| **MULTI_APPROVAL_BLOCK** | L4 关键风险 | 80-100 | 72h | 资源Owner+安全Owner → SOC+CISO 两阶段并行，含 TOTP+JIT；命中 SoD 硬阻断则直接阻断 |

## 快速开始

```bash
cd shared/projects/proj-perminexus/workspace/approval/

# 运行所有演示用例（含验收基准）
python3 approval_dag.py --demo

# JSON 输入
python3 approval_dag.py '{"risk_result":{"score":45,"risk_level":"L2","risk_label":"中风险","decision_type":"single_approval","is_blocked":false,"sod_conflicts":[],"reasons":[{"factor":"数据密级","score":15}]},"department":"RND"}'

# 文件输入
python3 approval_dag.py --file input.json

# 显式指定组织关系
python3 approval_dag.py '{"risk_result":{...},"department":"FIN","organization":{"resource_owner":"EMP-3000","resource_owner_name":"王财务","security_owner":"EMP-5000","security_owner_name":"赵安全","supervisor":"EMP-3001","supervisor_name":"张财务主管"}}'
```

## 输入格式

```json
{
  "risk_result": {
    "score": 75,
    "risk_level": "L3",
    "risk_label": "高风险",
    "decision_type": "parallel_approval",
    "is_blocked": false,
    "sod_conflicts": [],
    "reasons": [
      {"factor": "数据密级", "score": 30, "reason": "L4 高敏感"},
      {"factor": "权限敏感度", "score": 20, "reason": "高危"}
    ]
  },
  "department": "RND",
  "request_id": "REQ-001",
  "organization": {
    "resource_owner": "EMP-2000",
    "resource_owner_name": "李技术",
    "security_owner": "EMP-5000",
    "security_owner_name": "赵安全",
    "supervisor": "EMP-2001",
    "supervisor_name": "王研发主管"
  }
}
```

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| risk_result | object | ✅ | risk-intel 输出的风险评估结果 |
| risk_result.score | int | ✅ | 风险评分 0-100 |
| risk_result.risk_level | string | ✅ | L1/L2/L3/L4 |
| risk_result.is_blocked | bool | ✅ | 是否硬阻断 |
| risk_result.sod_conflicts | array | ✅ | SoD 冲突列表 |
| department | string | ❌ | 部门代码（RND/FIN/SEC/HR/BI），默认 RND |
| organization | object | ❌ | 自定义组织关系，未提供则使用内置示例数据 |

## 输出格式

### 终端输出（ASCII）

```
================================================================
  审批 DAG: REQ-ACB7AAA75EE9
  风险: L2 (中风险) | 评分: 45/100
  类型: SINGLE | SLA: 24h | 确认: 无
================================================================
  ▶ [start]  — 开始
  👤 [appr1] 李技术 — 资源Owner [⏱24h]
  ✓ [end]  — 结束
----------------------------------------------------------------
  审批路径:
    start → appr1
    appr1 → end
================================================================
  升级路径: 如果 24h 超时，升级至部门主管或安全Owner
```

### JSON 输出

```json
{
  "request_id": "REQ-ACB7AAA75EE9",
  "risk_level": "L2",
  "risk_label": "中风险",
  "risk_score": 45,
  "approval_type": "SINGLE",
  "nodes": [
    {
      "id": "start",
      "approver": "start",
      "approver_name": "",
      "role": "开始",
      "required": false,
      "sla_hours": 0,
      "confirmation": ""
    },
    {
      "id": "appr1",
      "approver": "EMP-2000",
      "approver_name": "李技术",
      "role": "资源Owner",
      "required": true,
      "sla_hours": 24,
      "confirmation": ""
    },
    {
      "id": "end",
      "approver": "end",
      "approver_name": "",
      "role": "结束",
      "required": false,
      "sla_hours": 0,
      "confirmation": ""
    }
  ],
  "edges": [
    {"from": "start", "to": "appr1"},
    {"from": "appr1", "to": "end"}
  ],
  "sla": "24h",
  "escalation": "如果 24h 超时，升级至部门主管或安全Owner",
  "confirmation": "无",
  "is_blocked": false,
  "block_reason": "",
  "sod_conflicts": []
}
```

### Mermaid 流程图

```mermaid
graph TD
    start((▶ 开始))
    end((✓ 结束))
    appr1["李技术 (资源Owner)"]
    start --> appr1
    appr1 --> end
```

## DAG 类型与规则

### 1. AUTO — 快车道（L1）

```
start → auto_approved → end
```

- **触发**：风险评分 0-29，低风险
- **流程**：系统自动批准，无人工审批
- **SLA**：N/A
- **适用场景**：基线匹配的标准权限开通

### 2. SINGLE — 单点审批（L2）

```
start → appr1 (资源Owner) → end
```

- **触发**：风险评分 30-59，中风险
- **流程**：资源Owner 单点审批
- **SLA**：24h，超时升级至部门主管
- **适用场景**：跨项目只读权限、低敏写入

### 3. PARALLEL — 并行审批（L3）

```
          ┌──→ appr1 (资源Owner) ──┐
start ────┤                        ├──→ join → end
          └──→ appr2 (安全Owner) ──┘
```

- **触发**：风险评分 60-79，高风险
- **流程**：资源Owner + 安全Owner 并行审批，双方均需通过
- **SLA**：48h，超时升级至 SOC
- **确认**：需要 JIT（临时授权最长 7 天）
- **适用场景**：跨部门高敏权限、支付/薪酬/安全类权限

### 4. MULTI_APPROVAL_BLOCK — 多方审批/阻断（L4）

#### 4a. 正常多方审批路径

```
          ┌──→ appr1 (资源Owner) ──┐                   ┌──→ appr3 (SOC) ──┐
start ────┤                        ├──→ join1 ────────┤                  ├──→ join2 → end
          └──→ appr2 (安全Owner) ──┘                   └──→ appr4 (CISO) ─┘
                   Stage 1                                      Stage 2
```

- **触发**：风险评分 80-100，关键风险（非硬阻断）
- **流程**：两阶段并行审批
  - Stage 1：资源Owner + 安全Owner
  - Stage 2：SOC安全运营中心 + CISO首席信息安全官
- **SLA**：72h，超时升级至 CISO 并抄送安全委员会
- **确认**：需要 TOTP + JIT
- **适用场景**：极高风险权限变更、SoD 冲突但可例外审批

#### 4b. 硬阻断路径

```
start → blocked → end
```

- **触发**：硬阻断规则命中（super_admin、prod_delete、SoD 硬性禁配）
- **流程**：直接阻断，需安全委员会特批 + CISO 审批后方可例外
- **适用场景**：SoD-01~06 冲突、超级管理员权限申请

## SoD 冲突处理

引擎与 risk-intel 的 SoD 规则协同工作：

| SoD 规则 | 冲突对 | 编排处置 |
|---------|--------|---------|
| SOD-01 | 供应商银行账户修改 ⇄ 付款操作 | 硬阻断 → MULTI_APPROVAL_BLOCK |
| SOD-02 | 创建供应商 ⇄ 审批付款 | 硬阻断 → MULTI_APPROVAL_BLOCK |
| SOD-03 | 付款执行 ⇄ 付款审批 | 硬阻断 → MULTI_APPROVAL_BLOCK |
| SOD-04 | 薪酬读取 ⇄ 薪酬修改 | 硬阻断 → MULTI_APPROVAL_BLOCK |
| SOD-05 | 权限授予 ⇄ 权限审批 | 硬阻断 → MULTI_APPROVAL_BLOCK |
| SOD-06 | 生产库写 ⇄ 生产库审计 | 硬阻断 → MULTI_APPROVAL_BLOCK |

## 组织关系

引擎内置示例组织数据（`SAMPLE_ORG`），在 task-permi-001 数据基线就绪后可从 `data/departments.json` 加载。

当前内置部门：

| 部门代码 | 部门名称 | 资源Owner | 安全Owner |
|---------|---------|----------|----------|
| RND | 研发部 | 李技术 (EMP-2000) | 赵安全 (EMP-5000) |
| FIN | 财务部 | 王财务 (EMP-3000) | 赵安全 (EMP-5000) |
| SEC | 安全部 | 赵安全 (EMP-5000) | 赵安全 (EMP-5000) |
| HR | 人事部 | 孙人事 (EMP-4000) | 赵安全 (EMP-5000) |
| BI | 数据分析部 | 陈数据 (EMP-6000) | 赵安全 (EMP-5000) |

SOC：SOC安全运营中心 (EMP-9000)  
CISO：CISO首席信息安全官 (EMP-9999)

## API 用法 (Python)

```python
from approval_dag import orchestrate, dag_to_dict, dag_to_mermaid, dag_to_ascii

# 编排审批 DAG
dag = orchestrate(
    risk_result={"score": 75, "risk_level": "L3", "risk_label": "高风险",
                 "decision_type": "parallel_approval", "is_blocked": False,
                 "sod_conflicts": [], "reasons": []},
    department="FIN",
    request_id="REQ-DEMO-001",
)

# 输出
print(dag.approval_type)   # "PARALLEL"
print(dag.sla)              # "48h"
print(dag_to_dict(dag))     # JSON 字典
print(dag_to_ascii(dag))   # 终端 ASCII
print(dag_to_mermaid(dag)) # Mermaid 图
```

## 验收基准

### 用例 1：关键风险—SoD冲突 — 多方审批 + TOTP + JIT（score 91）

**输入**：
```json
{"risk_result": {"score": 91, "risk_level": "L4", "decision_type": "block", "is_blocked": true, "sod_conflicts": [{"rule": "SOD-01"}]}, "department": "FIN"}
```

**输出**：`approval_type: MULTI_APPROVAL_BLOCK`、`confirmation: TOTP + JIT`、`is_blocked: true`

### 用例 2：中风险 — 单点审批（score 45）

**输入**：
```json
{"risk_result": {"score": 45, "risk_level": "L2", "decision_type": "single_approval", "is_blocked": false}, "department": "RND"}
```

**输出**：`approval_type: SINGLE`、`sla: 24h`、`escalation: 24h 超时升级`

✅ 全部通过（`python3 approval_dag.py --demo`）

## 交付文件

```
workspace/approval/
├── approval_dag.py     # 审批 DAG 编排引擎（CLI + API）
└── README.md           # 本文档
```

## 下游集成

输出 DAG 由下游消费：
- **execution-agent** (task-permi-007)：按 DAG 节点顺序执行审批、等待审批人确认
- **audit-verifier** (task-permi-008)：将 DAG 纳入审计证据包
- **governance-learner** (task-permi-009)：分析 DAG 模式（审批时长、瓶颈）

## 依赖

- Python 3.8+
- 无外部依赖（纯标准库）
- 上游依赖：risk-intel (task-permi-004)
- 组织数据依赖：task-permi-001（未就绪，使用内置示例数据）
