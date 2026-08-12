# PermiNexus 风险智能引擎

**组件**：Risk Intelligence Engine  
**任务**：task-permi-004  
**版本**：v1.0

## 概述

风险智能引擎是 PermiNexus 企业级 IGA 系统的核心风险评估模块，提供：

- **0-100 动态风险评分**：多因子加权（数据密级、权限敏感度、SoD冲突、权限集中度、角色基线、职级越权）
- **SoD 冲突路径检测**：完整实现 SOD-01~06 硬性职责分离规则
- **硬阻断规则**：显式禁配对（super_admin、prod_delete）+ 严重 SoD 冲突直接短路
- **可解释输出**：每个评分因子逐项说明来源，冲突路径可追溯

## 快速开始

```bash
cd shared/projects/proj-perminexus/workspace/risk/

# 运行所有演示用例
python risk_engine.py --demo

# JSON 输入
python risk_engine.py '{"role":"PAY_CORE_ROLE","target_perm":"PAY_WRITE","existing_perms":["MODIFY_SUPPLIER_BANK_ACCOUNT"]}'

# 文件输入
python risk_engine.py --file input.json
```

## 输入格式

```json
{
  "role": "PAY_CORE_ROLE",
  "target_perm": "PAY_WRITE",
  "existing_perms": ["MODIFY_SUPPLIER_BANK_ACCOUNT", "INITIATE_PAYMENT", "ledger_write"],
  "applicant_level": "P7"
}
```

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| role | string | ✅ | 申请者当前角色 |
| target_perm | string | ✅ | 目标申请的权限 |
| existing_perms | string[] | ✅ | 申请者已有权限列表 |
| applicant_level | string | ❌ | 申请者职级（P6-P10） |

## 输出格式

```json
{
  "score": 100,
  "risk_level": "L4",
  "risk_label": "关键风险",
  "decision_type": "block",
  "decision_desc": "直接阻断 — SoD 硬性禁配，需安全委员会特批+CISO审批。",
  "is_blocked": true,
  "block_reason": "SoD 硬性禁配冲突: SOD-01。...",
  "reasons": [
    {"factor": "SoD冲突（硬性禁配）", "score": 40, "reason": "..."},
    {"factor": "数据密级", "score": 30, "reason": "..."},
    {"factor": "权限敏感度", "score": 20, "reason": "..."},
    {"factor": "权限集中度", "score": 5, "reason": "..."},
    {"factor": "角色风险基线", "score": 10, "reason": "..."}
  ],
  "sod_conflicts": [
    {
      "pair": ["modify_supplier_bank_account", "pay_write"],
      "rule": "SOD-01",
      "name": "供应商银行账户修改 vs 付款操作",
      "description": "...",
      "severity": "HARD_BLOCK",
      "action": "..."
    }
  ]
}
```

## 评分体系

### 因子权重

| 因子 | 分值范围 | 说明 |
|------|---------|------|
| 数据密级 | 0-30 | L1=0, L2=5, L3=15, L4=30 |
| 权限敏感度 | 0-35 | standard=0, sensitive=10, high_risk=20, critical=35 |
| SoD 冲突 | +40 | 触发 SoD 硬性禁配 → 起步 80 分 |
| 权限集中度 | 0-15 | 已有权限数量越多，攻击面越大 |
| 角色风险基线 | 0-10 | 按角色预设（PAY/SEC/SALARY=10, FIN=5） |
| 职级越权 | 0-10 | P6及以下申请高危权限加分 |

总分上限 100。

### 风险等级 → 决策

| 分数 | 等级 | 决策 |
|------|------|------|
| 0-29 | L1 低风险 | 自动执行，事后通知 |
| 30-59 | L2 中风险 | 资源Owner单点审批 |
| 60-79 | L3 高风险 | 资源Owner+安全Owner并行审批 |
| 80-100 | L4 关键风险 | 多方审批+TOTP+JIT（或直接阻断） |

### 硬阻断规则

以下情况不进入评分流程，直接阻断：
- 申请 `super_admin` 权限
- 申请 `prod_delete` 权限  
- 命中 SoD 硬性禁配（SOD-01~06）

## SoD 规则清单

| 规则 | 冲突对 | 处置 |
|------|--------|------|
| SOD-01 | modify_supplier_bank_account ⇄ pay_write/pay_read/initiate_payment/approve_payment | 阻断 |
| SOD-02 | create_supplier ⇄ approve_payment | 阻断 |
| SOD-03 | execute_payment ⇄ approve_payment | 阻断 |
| SOD-04 | salary_read ⇄ salary_modify | 阻断 |
| SOD-05 | grant_permission ⇄ approve_permission | 阻断 |
| SOD-06 | prod_db_write ⇄ prod_db_audit | 阻断 |

## 完整判定示例

### 示例：SoD 冲突阻断

**输入**：
```json
{"role": "PAY_CORE_ROLE", "target_perm": "PAY_WRITE", "existing_perms": ["MODIFY_SUPPLIER_BANK_ACCOUNT", "INITIATE_PAYMENT", "ledger_write", "finance_read"], "applicant_level": "P7"}
```

**输出**：
```
风险评分:    100 / 100
风险等级:    L4（关键风险）
决策类型:    block
决策说明:    直接阻断 — SoD 硬性禁配

评分因子明细:
  [1] SoD冲突（硬性禁配）: +40 分
      SOD-01: modify_supplier_bank_account vs pay_write
  [2] 数据密级: +30 分 — L4 高敏感
  [3] 权限敏感度: +20 分 — 高危
  [4] 权限集中度: +5 分 — 已有 4 项权限
  [5] 角色风险基线: +10 分 — PAY_CORE_ROLE 敏感岗位

SoD 冲突详情:
  [1] SOD-01 — 供应商银行账户修改 vs 付款操作
      冲突: modify_supplier_bank_account ⇄ pay_write
      处置: 直接阻断；需安全委员会特批+CISO审批
```

### 示例：低风险自动批准

**输入**：
```json
{"role": "DEV_ROLE", "target_perm": "repo_read", "existing_perms": ["ci_read", "dashboard_readonly"], "applicant_level": "P6"}
```

**输出**：
```
风险评分:    5 / 100
风险等级:    L1（低风险）
决策类型:    auto_approve
决策说明:    自动执行，事后通知
```

## 文件结构

```
workspace/risk/
├── risk_engine.py      # 主引擎（风险评分 + SoD检测 + CLI）
├── sod_rules.py        # SOD-01~06 规则定义
└── README.md           # 本文档
```

## 依赖

- Python 3.8+
- 无外部依赖（纯标准库）
