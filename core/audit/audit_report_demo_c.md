# PermiNexus 审计报告

**TraceID**: `TRACE-PERMINEXUS-0BF32CDE2AEE`
**Request ID**: `REQ-DEMO-C-001`
**生成时间**: 2026-08-07 10:47:27 UTC
**核验结论**: `PASS`
**哈希链完整性**: ✅ 完整

## 1. 事件上下文（感知）

| 字段 | 值 |
|------|-----|
| 事件类型 | TRANSFER |
| 目标主体 | 张三 (EMP-001) |
| 操作 | 转岗: DEV_ROLE → PAY_CORE_ROLE |
| 资源 | RND-A → 支付核心组 |

## 2. 风险评估（判定）

| 字段 | 值 |
|------|-----|
| 风险评分 | 75/100 |
| 风险等级 | L3 (高风险) |
| 决策类型 | parallel |
| 是否阻断 | 否 |

### 风险因子
- 转岗跨部门：30 分 (RND→FIN 跨部门转岗)
- 权限敏感度：25 分 (授予 PAY_WRITE/LEDGER_WRITE/PROD_ADMIN 三项高危权限)
- 角色变更幅度：20 分 (研发→支付核心，权限集合完全变更)

## 3. 审批路径（审批）

| 字段 | 值 |
|------|-----|
| 审批类型 | PARALLEL |
| SLA | 48h |
| 确认方式 | 需要 TOTP + JIT |
| 升级策略 | 如果 48h 超时，升级至安全Owner上级 / SOC |
| 是否阻断 | 否 |
| 摘要 | 张三从研发A组转岗至支付核心组，回收 REPO_READ/CI_READ，授予 PAY_WRITE/LEDGER_WRITE/PROD_ADMIN，7天JIT过渡期。 |

### 审批节点
- **王五** (资源Owner (RND)) ✅ 必须
- **赵六** (安全Owner) ✅ 必须 [TOTP]

## 4. 执行结果（执行）

| 字段 | 值 |
|------|-----|
| 执行状态 | ✅ SUCCESS |
| 执行 ID | EXEC-DEMO-C-001 |
| TOTP 验证 | ✅ 通过 |
| 回滚可用 | 是 |
| JIT 授权 | 已启用, 过期: 2026-08-13T10:00:00Z |

### 变更明细

| # | 操作 | 权限 | 主体 | 结果 | 详情 |
|---|------|------|------|------|------|
| 1 | 授予 | PAY_WRITE | EMP-001 | ✅ ok | 授予支付核心权限 |
| 2 | 授予 | LEDGER_WRITE | EMP-001 | ✅ ok | 授予账本写入权限 |
| 3 | 授予 | PROD_ADMIN | EMP-001 | ✅ ok | 授予生产管理权限 |
| 4 | 回收 | REPO_READ | EMP-001 | ✅ ok | 回收研发仓库读取权限 |
| 5 | 回收 | CI_READ | EMP-001 | ✅ ok | 回收 CI 读取权限 |

## 5. 权限快照（核验）

**变更前权限**: REPO_READ, CI_READ
**变更后权限**: PAY_WRITE, LEDGER_WRITE, PROD_ADMIN

## 6. 核验结论

**综合结论**: `PASS`

- ✅ **审批路径完整性**: 审批链路完整: 王五 → 赵六
- ✅ **审批 SLA**: SLA 已设定: 48h
- ✅ **高危确认方式**: 确认方式: 需要 TOTP + JIT
- ✅ **快照一致性**: before→after 快照与变更记录一致
- ✅ **授权一致性**: 执行结果与差集完全一致 (授予 3 项, 回收 2 项)
- ✅ **JIT 临时授权**: JIT 已启用，过期时间: 2026-08-13T10:00:00Z
- ✅ **TOTP 双重认证**: TOTP 验证通过

## 7. 证据哈希链

**链根哈希**: `sha256:d24ac5b6ee9c2675e4b736d14f84e27cc27e8ccd9e14b3d5298e7c19a810d70c`
**证据块数**: 6
**链完整性**: ✅ 验证通过

- **event_context** (event): `sha256:fd5d6e0f2a95a0918abf856d217f476aeede34650416e081316a64c5ed7fa820`
- **risk_assessment** (risk): `sha256:1564a22b48d5d54e71c292413493f07659d17d54bf1f78ccaa8c39a55cc1eba8`
- **approval_dag** (approval): `sha256:1801efa98bebba027428b11cd44431ec3b0e3140404173b2d8b79f9ed72a132c`
- **execution_result** (execution): `sha256:b2fa05fb8d47f6b0f56de728a54eb59695214734be0da698ac438f14d5a030cf`
- **permission_snapshot** (snapshot): `sha256:c926b4be0a49aeeee9ad79ca65685f1a08d187c9ef9912d062f1ee74ae554382`
- **expected_delta** (delta): `sha256:d24ac5b6ee9c2675e4b736d14f84e27cc27e8ccd9e14b3d5298e7c19a810d70c`

---
*本报告由 PermiNexus Audit Verifier 自动生成，TraceID: `TRACE-PERMINEXUS-0BF32CDE2AEE`*