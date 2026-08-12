# Audit-Learning Loop — 审计-治理学习闭环

PermiNexus Phase 3 — 审计证据包与治理学习引擎的闭环集成。

## 定位

将 Phase 2 的**审计证据包**（Demo B SoD 阻断审计包、Demo C 转岗审计包）作为**治理学习引擎**的反馈输入，形成"审计发现 → 基线优化"的**闭环**，证明 PermiNexus 是持续学习的自主治理中枢。

## 闭环架构

```
┌──────────────────────────────────────────────────────────────┐
│                    审计-学习闭环                                │
│                                                              │
│  ┌──────────┐    ┌──────────────┐    ┌───────────────────┐  │
│  │ 审计证据包 │ → │ AuditSignal   │ → │ AuditSignal        │  │
│  │ (Demo B/C)│    │ Extractor     │    │ Analyzer           │  │
│  │           │    │ 提取治理信号   │    │ SoD确认/转岗模式/   │  │
│  │ 7证据块   │    │ 5类信号类型   │    │ JIT验证/风险分布    │  │
│  └──────────┘    └──────────────┘    └────────┬──────────┘  │
│                                               │              │
│                                               ▼              │
│  ┌──────────────────────────────────────────────────────┐   │
│  │              Governance Learner（治理学习引擎）          │   │
│  │  SoD分析器 · 闲置检测器 · 高频低风险识别 · 审批瓶颈分析  │   │
│  └──────────────────────────┬───────────────────────────┘   │
│                             │                                │
│                             ▼                                │
│  ┌─────────────┐    ┌───────────────┐    ┌───────────────┐  │
│  │ 基线更新建议 │ ←  │ 闭环断言验证   │ ←  │ 学习报告       │  │
│  │ (强化SOD-01) │    │ (5项断言全通过)│    │ (JSON + MD)   │  │
│  │ (推广JIT)    │    │               │    │               │  │
│  │ (标准化转岗) │    │               │    │               │  │
│  └─────────────┘    └───────────────┘    └───────────────┘  │
└──────────────────────────────────────────────────────────────┘
```

## 快速开始

```bash
# 运行闭环编排（演示模式）
python audit_learning_loop.py --demo

# 指定审计包目录和数据目录
python audit_learning_loop.py \
  --audit-dir ../audit \
  --data-dir ../../data \
  --output-dir .

# 仅运行，不保存文件
python audit_learning_loop.py
```

## 输入

| 输入 | 路径 | 说明 |
|------|------|------|
| 审计证据包 | `workspace/audit/audit_pack_demo_b.json` | Demo B SoD 阻断审计包（7 证据块） |
| 审计证据包 | `workspace/audit/audit_pack_demo_c.json` | Demo C 转岗审计包（7 证据块） |
| 数据基线 | `data/` | employees/departments/sod_rules 等 |
| 治理学习引擎 | `workspace/learning/governance_learner.py` | SoD分析器/闲置检测器等 |

## 输出

| 输出 | 说明 |
|------|------|
| `audit_learning_loop.py` | 闭环编排脚本（CLI 可运行） |
| `audit_learning_report.json` | 结构化闭环学习报告（含洞察 + 基线建议 + 断言） |
| `audit_learning_report.md` | 人类可读 Markdown 报告 |
| 本 README | 说明文档 |

## 信号类型

| 信号类型 | 触发条件 | 示例 |
|----------|----------|------|
| `HIGH_RISK_BLOCK` | 审计包中 SoD 冲突 + 阻断 | Demo B SOD-01 硬阻断 |
| `PERMISSION_CHANGE` | 转岗/角色变更（GRANT+REVOKE） | Demo C 转岗 3授2收 |
| `JIT_PRACTICE` | JIT 临时授权已启用 | Demo B/C 均启用 JIT |
| `LOW_RISK_AUTO` | 低风险自动审批 | score ≤ 29 |
| `STANDARD_REQUEST` | 标准权限申请 | 单次 GRANT/REVOKE |

## 洞察类型

| 类型 | 分析器 | 说明 |
|------|--------|------|
| `SOD_CONFIRMATION` | AuditSignalAnalyzer | 审计闭环确认 SoD 冲突有效性 |
| `GOOD_PRACTICE` | AuditSignalAnalyzer | 识别转岗+JIT+回收为良好实践 |
| `TRANSFER_PATTERN` | AuditSignalAnalyzer | 转岗权限变更模式分析 |
| `RISK_DISTRIBUTION` | AuditSignalAnalyzer | 风险等级分布 |
| `SLA_PATTERN` | AuditSignalAnalyzer | SLA 审批时效分析 |
| `CONFIRMATION_PATTERN` | AuditSignalAnalyzer | TOTP/JIT 确认方式统计 |
| `JIT_VERIFICATION` | AuditSignalAnalyzer | JIT 授权到期验证 |
| `SOD_RISK` | GovernanceLearner | 静态 SoD 冲突扫描 |
| `IDLE_PERMISSION` | GovernanceLearner | 闲置权限检测 |
| `HIGH_FREQ_LOW_RISK` | GovernanceLearner | 高频低风险自动基线 |
| `APPROVAL_BOTTLENECK` | GovernanceLearner | 审批瓶颈识别 |

## 闭环断言

| 断言 ID | 内容 | Demo 结果 |
|---------|------|-----------|
| AS-001 | Demo B SOD-01 冲突已确认 → 纳入高危基线 | ✅ 通过 |
| AS-002 | Demo C 转岗+JIT+回收 → 良好实践 → 推广 | ✅ 通过 |
| AS-003 | JIT 临时授权机制已验证 → 标准化推广 | ✅ 通过 |
| AS-004 | 所有审计包哈希链完整性验证 | ✅ 通过 |
| AS-005 | "审计发现 → 策略建议"因果链路成立（闭环） | ✅ 通过 |

## 基线更新建议

| 触发项 | 操作 | 策略路由 |
|--------|------|----------|
| SOD-01 | REINFORCE_HARD_BLOCK | HARD_BLOCK_BASELINE |
| TRANSFER_PERMISSION_CHANGE | PROMOTE_STANDARD_BASELINE | TRANSFER_STANDARD_BASELINE |
| JIT_TEMPORARY_AUTH | STANDARDIZE_JIT | JIT_MANDATORY_FOR_HIGH_RISK |

## 验收检查

```bash
python audit_learning_loop.py --demo
```

5 项验收全部通过：

- ✅ SoD 冲突确认 ≥1
- ✅ 良好实践识别 ≥1
- ✅ 基线建议 ≥3
- ✅ 闭环断言全部通过（5/5）
- ✅ 因果链路成立

## 因果链路示例

```
审计证据 → Demo B SOD-01 阻断（risk=95/L4/MULTI_APPROVAL_BLOCK）
    ↓ AuditsignalAnalyzer.analyze_sod_patterns()
治理信号 → "SOD-01 在审计闭环中得到验证，应保持 HARD_BLOCK 策略"
    ↓ StrategyOptimizer → baseline_updates
基线建议 → REINFORCE_HARD_BLOCK: 纳入高危基线强化规则库
    ↓ AS-001 断言验证
闭环确认 → ✅ 审计发现成功映射到策略优化建议
```

## 文件清单

```
workspace/learning/
├── audit_learning_loop.py       # 闭环编排脚本
├── audit_learning_report.json   # 结构化学习报告
├── audit_learning_report.md     # Markdown 学习报告
└── README.md                    # 本文件
```
