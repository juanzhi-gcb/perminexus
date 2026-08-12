# PermiNexus 权限执行引擎（Execution Engine）

> **task-permi-007** | 负责人：execution-agent  
> 上游依赖：task-permi-006 (approval_dag) · task-permi-002 (permission_delta)  
> 数据基线：task-permi-001 (data/)

---

## 架构

```
审批 DAG 结果          权限差集结果
(approval_dag.py)     (permission_delta.py)
       │                      │
       └──────────┬───────────┘
                  ▼
         ExecutionRequest
         {request_id, changes[{permission, action, subject}], risk_level, confirmation, totp_code}
                  │
                  ▼
     ┌────────────────────────────────┐
     │     ExecutionEngine.execute()   │
     │                                 │
     │  1. 幂等检查 (Idempotency)       │
     │  2. TOTP 认证 (高危操作)         │
     │  3. 拍快照 (Snapshot)            │
     │  4. 原子执行 (Transaction)       │
     │     ├── GRANT → JIT 临时授权    │
     │     └── REVOKE                  │
     │  5. 失败 → PARTIAL_ROLLBACK     │
     │  6. 成功 → 记录快照供回滚        │
     └────────────────────────────────┘
                  │
                  ▼
         ExecutionResult
         {status, changes, snapshot, jit, totp_verified, rollback_available}
```

## 核心能力

| 能力 | 说明 |
|------|------|
| **原子变更执行** | 变更要么全成功，要么全回滚（事务语义）；执行失败自动 PARTIAL_ROLLBACK |
| **JIT 临时授权** | 支持带过期时间的临时权限（默认 7 天），到期自动回收 |
| **幂等批次号** | 同一 `request_id` 重复执行直接拦截，返回已执行结果 ID |
| **TOTP 高危认证** | L4 风险 / 高危权限操作（PAY_WRITE, PROD_ADMIN, USER_ADMIN 等）强制 TOTP 校验 |
| **回滚快照** | 执行前自动记录权限快照，支持通过 `execution_id` 一键回滚 |

## 用法

```bash
# 运行内置验收演示（4 个用例）
python execution_engine.py --demo

# JSON 文件输入
python execution_engine.py --file input.json

# 命令行直接输入
python execution_engine.py '{"request_id":"REQ-001","changes":[...],"risk_level":"L3","risk_score":75,"confirmation":"TOTP + JIT","totp_code":"A1B2C3","approved_by":["EMP-003"]}'

# 从 data/ 基线加载初始状态
python execution_engine.py --demo --data-dir ../../data/

# 生成 TOTP 验证码
python execution_engine.py --totp-gen

# 输出到文件
python execution_engine.py --file input.json --output result.json
```

## 输入格式

```json
{
  "request_id": "REQ-DEMO-B-001",
  "changes": [
    {"permission": "APPROVE_PAYMENT", "action": "GRANT",  "subject": "EMP-004"},
    {"permission": "REPO_READ",       "action": "REVOKE", "subject": "EMP-001"}
  ],
  "risk_level": "L4",
  "risk_score": 95,
  "confirmation": "TOTP + JIT",
  "totp_code": "709A8B",
  "approved_by": ["SEC-COMMITTEE", "CISO"]
}
```

## 输出格式

```json
{
  "request_id": "REQ-DEMO-B-001",
  "execution_id": "216e61f9-79d5-49c5-93df-f90bc60a7480",
  "status": "SUCCESS",
  "changes": [
    {"permission": "APPROVE_PAYMENT", "action": "GRANT", "subject": "EMP-004", "result": "ok", "detail": "JIT 临时授权 → APPROVE_PAYMENT，过期：2026-08-14T...", "jit": true, "expires_at": "2026-08-14T..."}
  ],
  "snapshot": {
    "subjects": {
      "EMP-004": {
        "permissions_before": ["FINANCE_READ", "INVOICE_CREATE", "MODIFY_SUPPLIER_BANK_ACCOUNT"],
        "permissions_after":  ["APPROVE_PAYMENT", "FINANCE_READ", "INVOICE_CREATE", "MODIFY_SUPPLIER_BANK_ACCOUNT"]
      }
    }
  },
  "jit": {"enabled": true, "grants": [{"permission": "APPROVE_PAYMENT", "subject": "EMP-004", "expires_at": "2026-08-14T..."}]},
  "totp_verified": true,
  "rollback_available": true,
  "rollback_id": "216e61f9-...",
  "error": null,
  "timestamp": "2026-08-07T09:13:27Z"
}
```

## 验收演示

| # | 场景 | 验证点 | 结果 |
|---|------|--------|------|
| 1 | **Demo B** — 特批后授予 APPROVE_PAYMENT | 快照 + TOTP 校验 + JIT + 幂等拦截 | ✅ SUCCESS |
| 2 | **Demo C** — 转岗 GRANT+REVOKE+JIT | 原子变更（5 条） + 7 天 JIT + 到期回收 | ✅ SUCCESS |
| 3 | 模拟失败 | 异常触发 → PARTIAL_ROLLBACK → 状态恢复 | ✅ PARTIAL_ROLLBACK |
| 4 | TOTP 缺失 | L4 高危操作无 TOTP → 直接拒绝 | ✅ FAILED |

## 运行验收

```bash
$ python execution_engine.py --demo

======================================================================
  PermiNexus 权限执行引擎 — 验收演示集
======================================================================

  ✅ Demo B — 授权 APPROVE_PAYMENT: SUCCESS
  ✅ Demo C — 转岗: SUCCESS
  ⚠️ 失败场景 — PARTIAL_ROLLBACK: PARTIAL_ROLLBACK
  ❌ TOTP 缺失被拒: FAILED
```

## 模块说明

| 类 | 职责 |
|----|------|
| `ExecutionEngine` | 核心引擎：协调幂等/TOTP/快照/JIT/回滚 |
| `PermissionStore` | 模拟 IAM/LDAP 权限存储（内存 dict） |
| `JITManager` | JIT 临时授权管理（过期时间 + 自动回收） |
| `IdempotencyTracker` | 幂等批次号追踪（request_id 去重） |
| `TOTPVerifier` | HMAC-SHA256 模拟 TOTP 验证器 |
| `ExecutionRequest` | 执行请求数据模型 |
| `ExecutionResult` | 执行结果数据模型 |
| `ExecutionSnapshot` | 权限快照数据模型 |
