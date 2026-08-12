# task-permi-007 — 权限执行 + JIT + 幂等回滚

**负责人**：execution-agent
**目标**：实现权限变更的原子执行、JIT 临时授权、幂等批次、TOTP 高危认证、回滚快照。

## 背景
- 权限变更动作来自审批 DAG 通过后（task-permi-006，approval-orchestrator 已完成：approval_dag.py）。
- 要变更的权限来自权限差集（task-permi-002，identity-twin 已完成：permission_delta.py 输出 ADD/REMOVE/...）。
- 数据基线在 data/（task-permi-001 你已完成）。

## 任务内容
实现权限执行引擎：
输入：一个执行指令（如 {request_id, changes: [{permission, action: GRANT/REVOKE, subject, expires_at?}], risk_level, confirmation}）。
输出：执行结果（成功/失败、变更明细、回滚快照、批次号）。

### 核心能力
1. **原子变更执行**：权限变更要么全成功要么全回滚（事务语义）
2. **JIT 临时授权**：支持带过期时间的临时权限（如 7 天后自动回收），用于转岗过渡期/高风险操作
3. **幂等批次号**：同一 request_id 重复执行不重复变更（幂等）
4. **TOTP 高危认证**：高风险/关键操作需携带一次性 TOTP 校验码方可执行
5. **回滚快照**：执行前记录当前权限快照，执行后可一键回滚到快照

### 输出格式
```json
{
  "request_id": "...",
  "execution_id": "...",
  "status": "SUCCESS | FAILED | PARTIAL_ROLLBACK",
  "changes": [{"permission": "PAY_WRITE", "action": "GRANT", "result": "ok"}],
  "snapshot": {"subject": "...", "permissions_before": [...], "permissions_after": [...]},
  "jit": {"enabled": true, "expires_at": "..."},
  "totp_verified": true,
  "rollback_path": "可用"
}
```

## 交付
输出到 `shared/projects/proj-perminexus/workspace/execution/`：
- `execution_engine.py` —— 权限执行主程序（CLI 可运行）
- `README.md` —— 用法 + 一个完整执行示例

## 验收
- 能对 Demo B 的执行（在特批后授予 APPROVE_PAYMENT）记录快照、TOTP 校验、幂等批次
- 能对 Demo C 的执行（转岗：GRANT PAY 权限 + REVOKE DEV 权限 + 7 天 JIT 过渡）正确执行并支持到期回收
- 模拟一次失败 → 展示 PARTIAL_ROLLBACK 回滚

完成后 @manager 汇报，附代码 + 执行示例。
