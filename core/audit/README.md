# Audit Verifier — 审计核验引擎

PermiNexus 7号 Agent（审计与核验 Agent），负责验证执行结果并固化审计证据。

## 核心能力

| 能力 | 说明 |
|------|------|
| **审计证据包构建** | 收集审批凭证、执行结果、权限快照 (before/after)，打包为结构化证据集 |
| **Hash 链绑定** | SHA-256 哈希链防篡改，每块证据哈希 = SHA-256(前块哈希 ‖ 当前块 JSON) |
| **TraceID 追踪** | 全局 TraceID 串联 感知→判定→审批→执行→审计 全链路 |
| **结果核验** | 执行结果 vs 应有变更差集比对、审批 DAG 一致性检查、快照一致性检查 |
| **合规审计报告** | 自动生成人类可读 Markdown 审计报告 |
| **篡改检测** | 任意证据字段被修改 → 哈希不匹配立即识别 |

## 快速开始

```bash
# 运行内置演示（Demo B + Demo C + 防篡改）
python audit_verifier.py --demo

# 从 JSON 文件输入
python audit_verifier.py --file input.json

# 直接 JSON 字符串输入
python audit_verifier.py '{"request_id":"REQ-001", ...}'

# 输出审计包到文件
python audit_verifier.py --demo --output audit_result.json

# 输出审计报告
python audit_verifier.py --demo --report audit_report.md
```

## 输入格式

```json
{
  "request_id": "REQ-001",
  "event_context": {
    "event_type": "PERMISSION_REQUEST",
    "target": "刘工 (EMP-004)",
    "action": "APPROVE_PAYMENT",
    "resource": "财务付款审批权限",
    "timestamp": "2026-08-06T09:00:00Z"
  },
  "risk_result": {
    "score": 95,
    "risk_level": "L4",
    "risk_label": "关键风险",
    "decision_type": "multi_approval",
    "is_blocked": true,
    "sod_conflicts": [
      {"rule": "SOD-01", "name": "...", "severity": "HARD_BLOCK", "description": "..."}
    ],
    "reasons": [...]
  },
  "approval_dag": {
    "approval_type": "MULTI_APPROVAL_BLOCK",
    "nodes": [...],
    "edges": [...],
    "sla": "72h",
    "confirmation": "需要 TOTP + JIT",
    "is_blocked": false
  },
  "execution_result": {
    "status": "SUCCESS",
    "changes": [
      {"permission": "APPROVE_PAYMENT", "action": "GRANT", "subject": "EMP-004", "result": "ok"}
    ],
    "jit": {"enabled": true, "expires_at": "..."},
    "totp_verified": true
  },
  "permission_snapshot": {
    "before": ["FINANCE_READ", "INVOICE_CREATE", "MODIFY_SUPPLIER_BANK_ACCOUNT"],
    "after": ["FINANCE_READ", "INVOICE_CREATE", "MODIFY_SUPPLIER_BANK_ACCOUNT", "APPROVE_PAYMENT"]
  },
  "expected_delta": {
    "changes": [
      {"permission": "APPROVE_PAYMENT", "action": "GRANT"}
    ]
  }
}
```

## 输出格式

```json
{
  "trace_id": "TRACE-PERMINEXUS-35A7F8AA582A",
  "request_id": "REQ-DEMO-B-001",
  "generated_at": "2026-08-07T10:45:00Z",
  "verification": {
    "status": "PASS",
    "checks": [
      {"check": "审批路径完整性", "result": "ok", "detail": "审批链路完整: 安全委员会 → 企业 CISO"},
      {"check": "授权一致性", "result": "ok", "detail": "执行结果与差集完全一致 (授予 1 项, 回收 0 项)"},
      {"check": "快照一致性", "result": "ok", "detail": "before→after 快照与变更记录一致"},
      {"check": "JIT 临时授权", "result": "ok", "detail": "JIT 已启用，过期时间: 2026-08-13T09:00:00Z"},
      {"check": "TOTP 双重认证", "result": "ok", "detail": "TOTP 验证通过"}
    ]
  },
  "evidence": {
    "event": {"data": {...}, "hash": "sha256:..."},
    "risk": {"data": {...}, "hash": "sha256:..."},
    "approval": {"data": {...}, "hash": "sha256:..."},
    "execution": {"data": {...}, "hash": "sha256:..."},
    "snapshot": {"data": {...}, "hash": "sha256:..."},
    "delta": {"data": {...}, "hash": "sha256:..."},
    "chain": {
      "blocks": [...],
      "chain_root": "sha256:cd80ac8f...",
      "block_count": 6
    }
  },
  "report": "# PermiNexus 审计报告\n...",
  "tamper_check": {
    "chain_valid": true,
    "mismatches": []
  }
}
```

## 验收演示

### Demo B — SoD 冲突阻断

**场景**：刘工 (EMP-004) 已持有 `MODIFY_SUPPLIER_BANK_ACCOUNT`，申请 `APPROVE_PAYMENT` 触发 SOD-01 硬阻断，经安全委员会 + CISO 特批后授予。

```
TraceID: TRACE-PERMINEXUS-35A7F8AA582A
核验结论: PASS
哈希链根: sha256:cd80ac8f5e371a6a6f34b94ea41aebac8ebcd75e9f1ea395cfd2bd33eed19761
证据块数: 6

✅ 审批路径完整性: 安全委员会 → 企业 CISO
✅ 审批 SLA: 72h
✅ 高危确认方式: TOTP + JIT
✅ 快照一致性: before→after 一致
✅ 授权一致性: 授予 1 项 (APPROVE_PAYMENT)
✅ JIT 临时授权: 2026-08-13T09:00:00Z 到期
✅ TOTP 双重认证: 通过
```

### Demo C — 转岗执行

**场景**：张三 (EMP-001) 从研发A组转岗至支付核心组，回收 `REPO_READ`/`CI_READ`，授予 `PAY_WRITE`/`LEDGER_WRITE`/`PROD_ADMIN`。

```
TraceID: TRACE-PERMINEXUS-0BF32CDE2AEE
核验结论: PASS
哈希链根: sha256:d24ac5b6ee9c2675e4b736d14f84e27cc27e8ccd9e14b3d5298e7c19a810d70c
证据块数: 6

✅ 审批路径完整性: 王五 (资源Owner) → 赵六 (安全Owner)
✅ 授权一致性: 执行结果与差集完全一致 (授予 3 项, 回收 2 项)
✅ 快照一致性: before→after 一致
✅ JIT: 7天过渡期
```

### Demo 3 — 防篡改检测

篡改快照数据 (after 中加入 `SUPER_ADMIN`) → 所有哈希不匹配：

```
检测结果: ❌ 检测到篡改
  event: ❌ 不匹配
  risk: ❌ 不匹配
  approval: ❌ 不匹配
  execution: ❌ 不匹配
  snapshot: ❌ 不匹配
  delta: ❌ 不匹配
```

## 核验检查项

| 检查项 | 说明 | 触发条件 |
|--------|------|----------|
| 审批路径完整性 | 审批链路是否有审批人 | 始终执行 |
| 审批阻断检查 | 阻断理由是否完备 | approval_dag.is_blocked=true |
| 审批 SLA | SLA 是否设定 | sla 非空且非 N/A |
| 高危确认方式 | L3/L4 是否要求 TOTP/JIT | risk_level ∈ {L3, L4} |
| 授权一致性 | 执行结果 vs 差集 | expected_delta 提供时 |
| 快照一致性 | before→after 与变更记录是否一致 | 始终执行 |
| JIT 临时授权 | JIT 是否启用及过期时间 | jit.enabled=true |
| TOTP 双重认证 | TOTP 验证状态 | execution_result 含 totp_verified |

## 哈希链防篡改原理

```
Block 0: event_context     → H0 = SHA-256(0x00*32 ‖ event_json)
Block 1: risk_assessment   → H1 = SHA-256(H0 ‖ risk_json)
Block 2: approval_dag      → H2 = SHA-256(H1 ‖ approval_json)
Block 3: execution_result  → H3 = SHA-256(H2 ‖ execution_json)
Block 4: permission_snapshot→ H4 = SHA-256(H3 ‖ snapshot_json)
Block 5: expected_delta    → H5 = SHA-256(H4 ‖ delta_json)
                             ↳ chain_root = H5
```

任意一块数据被修改→该块及后续所有哈希均不匹配→篡改立即被识别。

## 文件清单

```
workspace/audit/
├── audit_verifier.py          # 审计核验引擎主程序
├── README.md                  # 本文件
├── audit_pack_demo_b.json     # Demo B 审计证据包 (JSON)（示例）
├── audit_pack_demo_c.json     # Demo C 审计证据包 (JSON)（示例）
├── audit_report_demo_b.md     # Demo B 审计报告 (Markdown)（示例）
└── audit_report_demo_c.md     # Demo C 审计报告 (Markdown)（示例）
```
