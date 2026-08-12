# PermiNexus 审计报告

**TraceID**: `TRACE-PERMINEXUS-35A7F8AA582A`
**Request ID**: `REQ-DEMO-B-001`
**生成时间**: 2026-08-07 10:47:27 UTC
**核验结论**: `PASS`
**哈希链完整性**: ✅ 完整

## 1. 事件上下文（感知）

| 字段 | 值 |
|------|-----|
| 事件类型 | PERMISSION_REQUEST |
| 目标主体 | 刘工 (EMP-004) |
| 操作 | APPROVE_PAYMENT |
| 资源 | 财务付款审批权限 |

## 2. 风险评估（判定）

| 字段 | 值 |
|------|-----|
| 风险评分 | 95/100 |
| 风险等级 | L4 (关键风险) |
| 决策类型 | multi_approval |
| 是否阻断 | 是 |

### SoD 冲突
- **SOD-01** — 供应商银行账户修改 vs 付款操作: 刘工(EMP-004)已持有 MODIFY_SUPPLIER_BANK_ACCOUNT，申请 APPROVE_PAYMENT 触发 SOD-01 硬阻断

### 风险因子
- SoD冲突（硬性禁配）：50 分 (SOD-01: 供应商银行账户修改 vs 付款操作)
- 权限敏感度：25 分 (APPROVE_PAYMENT 为高危财务权限)
- 数据密级：20 分 (L4 高敏感 — 涉及资金流出)

## 3. 审批路径（审批）

| 字段 | 值 |
|------|-----|
| 审批类型 | MULTI_APPROVAL_BLOCK |
| SLA | 72h |
| 确认方式 | 需要 TOTP + JIT |
| 升级策略 | 如果 72h 任一节点超时，升级至 CEO 最终审批 |
| 是否阻断 | 否 |
| 摘要 | 刘工申请 APPROVE_PAYMENT 权限，触发 SOD-01 硬阻断。需安全委员会 + CISO 双重特批，TOTP+JIT 双重确认。 |

### 审批节点
- **安全委员会** (SOC) ✅ 必须 [TOTP]
- **企业 CISO** (CISO) ✅ 必须 [TOTP + JIT]

## 4. 执行结果（执行）

| 字段 | 值 |
|------|-----|
| 执行状态 | ✅ SUCCESS |
| 执行 ID | EXEC-DEMO-B-001 |
| TOTP 验证 | ✅ 通过 |
| 回滚可用 | 是 |
| JIT 授权 | 已启用, 过期: 2026-08-13T09:00:00Z |

### 变更明细

| # | 操作 | 权限 | 主体 | 结果 | 详情 |
|---|------|------|------|------|------|
| 1 | 授予 | APPROVE_PAYMENT | EMP-004 | ✅ ok | SOD-01 已特批 — 安全委员会 + CISO 审批通过，授予 APPROVE_PAYMENT |

## 5. 权限快照（核验）

**变更前权限**: FINANCE_READ, INVOICE_CREATE, MODIFY_SUPPLIER_BANK_ACCOUNT
**变更后权限**: FINANCE_READ, INVOICE_CREATE, MODIFY_SUPPLIER_BANK_ACCOUNT, APPROVE_PAYMENT

## 6. 核验结论

**综合结论**: `PASS`

- ✅ **审批路径完整性**: 审批链路完整: 安全委员会 → 企业 CISO
- ✅ **审批 SLA**: SLA 已设定: 72h
- ✅ **高危确认方式**: 确认方式: 需要 TOTP + JIT
- ✅ **快照一致性**: before→after 快照与变更记录一致
- ✅ **授权一致性**: 执行结果与差集完全一致 (授予 1 项, 回收 0 项)
- ✅ **JIT 临时授权**: JIT 已启用，过期时间: 2026-08-13T09:00:00Z
- ✅ **TOTP 双重认证**: TOTP 验证通过

## 7. 证据哈希链

**链根哈希**: `sha256:cd80ac8f5e371a6a6f34b94ea41aebac8ebcd75e9f1ea395cfd2bd33eed19761`
**证据块数**: 6
**链完整性**: ✅ 验证通过

- **event_context** (event): `sha256:3f05e34e4be8b385153db0558e6f760b10afa0313c9124c0e8408c8132a5910a`
- **risk_assessment** (risk): `sha256:2976e80c1303d91b1426f4b47dab2e16967b6244d86056f167ff7077d244c828`
- **approval_dag** (approval): `sha256:d2b59fc09ea0441eacea1f4a1c216e3a7c2c705093f7476d17d717b4c495e665`
- **execution_result** (execution): `sha256:977b865ce00975ffd3ab8bbaafc6d8bfc8e2d44ee230d9ff19b0ac9c67336349`
- **permission_snapshot** (snapshot): `sha256:b3b60af32e694d6fd13b7064ca9e9a7bedb4daff6aa17d2f2fba2f28d6f926ed`
- **expected_delta** (delta): `sha256:cd80ac8f5e371a6a6f34b94ea41aebac8ebcd75e9f1ea395cfd2bd33eed19761`

---
*本报告由 PermiNexus Audit Verifier 自动生成，TraceID: `TRACE-PERMINEXUS-35A7F8AA582A`*