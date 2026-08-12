# PermiNexus 治理学习引擎 (Governance Learner)

**组件**：Governance Learning Engine  
**Agent**：governance-learner（8号 Agent）  
**任务**：task-permi-009  
**版本**：v1.0

## 概述

治理学习引擎是 PermiNexus 企业级 IGA 系统的自主学习与策略优化模块，提供：

- **闲置权限检测**：基于模拟访问日志 + 结构分析，识别长期未使用的权限并建议回收（`least privilege`）
- **高频低风险模式识别**：分析角色-权限映射，识别风险评分 <30 的权限组合，建议纳入自动基线（推进自动化）
- **SoD 冲突暴露面分析**：对照 6 条 SoD 规则（SOD-01~06），扫描全部 10 名员工的权限分配，检出显式与隐式冲突
- **审批瓶颈识别**：分析安全Owner 集中度、审批人自身合规性、高危权限集中度
- **策略优化建议**：汇总为可执行的基线更新建议（人工确认后生效）

## 快速开始

```bash
cd shared/projects/proj-perminexus/workspace/learning/

# 运行完整分析（演示模式）
python governance_learner.py --demo

# 指定数据目录
python governance_learner.py --data-dir ../../data

# 输出到文件
python governance_learner.py --output governance_learner_report.json
```

## 分析方法

### 1. 闲置权限检测

#### 模拟访问日志策略
| 权限类型 | 模拟概率 | 检查点 |
|---------|---------|--------|
| 角色基线权限 | 90% | 每 3 天 |
| 额外权限 | 30% | 每 3 天 |

#### 闲置判定规则
- **90天无访问** → 标记闲置
- **120天低频使用（≤3次）** → 标记审查候选
- **结构分析补充**：额外权限超过角色基线 → 标记审查候选

### 2. 高频低风险模式

风险评分估算：
```
风险评分 = 数据密级分(0-30) + 权限敏感度分(0-35)
```

| 数据密级 | 分数 | 敏感度 | 分数 |
|---------|------|--------|------|
| L1_PUBLIC | 0 | standard | 0 |
| L2_INTERNAL | 5 | sensitive | 10 |
| L3_SENSITIVE | 15 | high_risk | 20 |
| L4_HIGHLY_SENSITIVE | 30 | critical | 35 |

评分 <30 → L1 低风险 → 候选自动基线

### 3. SoD 冲突检测

- 优先读取 `current_assignments.json` 中声明的 `sod_violations`
- 额外扫描所有 6 条 SoD 规则，检出未声明冲突
- 计算暴露面比率（受影响员工 / 总员工数）

### 4. 审批瓶颈

| 瓶颈类型 | 检测逻辑 | 输入 |
|---------|---------|------|
| 安全Owner集中度 | 同一人兼任 ≥4 个部门安全Owner | departments.json |
| 审批人合规冲突 | 资源Owner自身存在SoD违规 | departments.json + current_assignments.json |
| 高危权限集中 | 单个员工持有 ≥3 项高危/关键权限 | current_assignments.json + roles_permissions.json |

## 输出格式

```json
{
  "report_id": "GLR-YYYYMMDD-HHMMSS",
  "generated_by": "governance-learner (task-permi-009)",
  "generated_at": "2026-08-07T09:00:00Z",
  "period": "2026-08",
  "summary": {
    "total_insights": 21,
    "idle_permissions": 6,
    "high_freq_low_risk": 8,
    "sod_risks": 2,
    "approval_bottlenecks": 4,
    "baseline_updates": 18
  },
  "insights": [
    {
      "type": "IDLE_PERMISSION | HIGH_FREQ_LOW_RISK | SOD_RISK | APPROVAL_BOTTLENECK",
      "employee_id": "EMP-002",
      "employee_name": "李四",
      "role": "DEV_ROLE",
      "permission": "CROSS_PROJECT_READONLY",
      "significance": "高/中/低",
      "finding": "...",
      "suggestion": "..."
    }
  ],
  "baseline_updates": [
    {
      "permission": "...",
      "action": "纳入自动基线 | 回收 | 立即回收或特批 | 安全Owner分散化",
      "reason": "..."
    }
  ]
}
```

## 验收结果（2026-08-07）

| 指标 | 目标 | 实际 | 状态 |
|------|------|------|------|
| SoD 冲突检测 ≥2 | ≥2 | 2 | ✅ |
| 闲置权限检测 ≥2 | ≥2 | 6 | ✅ |
| 高频低风险 ≥2 | ≥2 | 8 | ✅ |
| 命中 task-permi-001 故意埋点 | ✅ | SOD-04 (钱七), SOD-02 (吴十) | ✅ |

### 关键发现摘要

#### 闲置权限（6处）
| 员工 | 权限 | 原因 |
|------|------|------|
| 李四 (EMP-002) | CROSS_PROJECT_READONLY | P7扩展权限，跨项目场景有限 |
| 王五 (EMP-003) | CROSS_DEPT_RESTRICTED | P8扩展权限，90天无跨部门访问 |
| 刘工 (EMP-004) | MODIFY_SUPPLIER_BANK_ACCOUNT | 超出FIN_ROLE基线1项 |
| 钱七 (EMP-007) | SALARY_MODIFY | 超出SALARY_ROLE基线1项 + SOD-04 |
| 吴十 (EMP-010) | APPROVE_PAYMENT, CREATE_SUPPLIER | 超出FIN_ROLE基线2项 + SOD-02 |

#### SoD 冲突（2处，均为 task-permi-001 故意埋点）
- **SOD-04**：钱七 (EMP-007) — SALARY_READ + SALARY_MODIFY
- **SOD-02**：吴十 (EMP-010) — CREATE_SUPPLIER + APPROVE_PAYMENT

#### 高频低风险 → 自动基线候选（8个）
- BI_ROLE: BI_ANALYST (评分5), DASHBOARD_READONLY (评分0)
- DEV_ROLE: REPO_READ (评分5), CI_READ (评分5)
- FIN_ROLE: FINANCE_READ (评分25), INVOICE_CREATE (评分25)
- SALARY_ROLE: SALARY_READ (评分25), HRADMIN_BASIC (评分25)

#### 审批瓶颈（4个）
1. 赵六 — 兼任5个部门安全Owner（单点故障）
2. 吴十 — 财务部资源Owner自身存在SOD-02违规
3. 赵六 — 集中持有3项高危权限（SEC_AUDIT/POLICY_WRITE/USER_ADMIN）
4. 孙八 — 集中持有3项关键权限（PAY_WRITE/LEDGER_WRITE/PROD_ADMIN）

## 文件结构

```
workspace/learning/
├── governance_learner.py      # 治理学习主程序（CLI + Python API）
├── governance_learner_report.json  # 最新分析报告（JSON）
└── README.md                  # 本文档
```

## 依赖

- Python 3.8+
- 无外部依赖（纯标准库）
- 数据依赖：task-permi-001 数据基线（data/ 目录）

## 安全声明

本引擎遵循「**只提建议，不直接修改生产策略**」原则：
- 所有 baseline_updates 均标注 `action` 和 `reason`，供治理管理员人工审核
- 不执行权限变更、不修改生产策略、不触发自动审批
- 形成 **发现→评估→建议→人工批准→灰度→验证→生效** 的安全自进化闭环
