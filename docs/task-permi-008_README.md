# task-permi-008 — 审计证据包 + 结果核验

**负责人**：audit-verifier
**目标**：核验权限执行结果，构建审计证据包（审批凭证/执行快照/Hash），绑定 TraceID。

## 背景
- 权限执行由 execution-agent（task-permi-007）完成。
- 审批流转由 approval-orchestrator（task-permi-006）。
- 组织架构在 data/departments.json。

## 任务内容
实现审计核验引擎：
输入：一个治理任务的完整上下文（request_id + 审批决策 + 执行结果 + 权限快照）。
输出：审计证据包（可审计、不可篡改、可追溯）。

### 核心能力
1. **审计证据包构建**：收集审批凭证（谁批准/何时）、执行结果（变更明细）、权限快照（before/after），打包成结构化证据集
2. **Hash 链绑定**：对关键证据计算 SHA-256 哈希，形成防篡改链（Evidence Hash Chain）
3. **TraceID 追踪**：为每个治理任务生成/绑定全局 TraceID，串联 感知→判定→审批→执行→审计 全链路
4. **结果核验**：比对"执行结果 vs 应有变更"（与 permission_delta 差集、审批 DAG 是否一致），输出核验结论
5. **合规审计报告**：汇总成一份可读的审计报告（谁、何时、为何、改了什么、是否合规）

### 输出格式
```json
{
  "trace_id": "...",
  "request_id": "...",
  "verification": {"status": "PASS|WARN|FAIL", "checks": [{"check": "...", "result": "ok", "detail": "..."}]},
  "evidence": {
    "approval": {"approver": "...", "decision": "APPROVED", "ts": "...", "hash": "sha256:..."},
    "execution": {"status": "SUCCESS", "changes": [...], "hash": "sha256:..."},
    "snapshot": {"before": [...], "after": [...], "hash": "sha256:..."},
    "chain_root": "哈希链根"
  },
  "report": "人类可读的审计报告文本"
}
```

## 交付
输出到 `shared/projects/proj-perminexus/workspace/audit/`：
- `audit_verifier.py` —— 审计证据包 + 核验主程序（CLI 可运行）
- `README.md` —— 用法 + 一个完整审计包示例

## 验收
- 能对 Demo B（SoD 阻断）生成完整审计证据包（阻断理由、审批路径、哈希链）
- 能对 Demo C（转岗执行）核验"执行结果与差集一致"，生成 TraceID 串全链路
- 篡改任一证据字段 → 哈希不匹配被识别（防篡改演示）

完成后 @manager 汇报，附代码 + 审计包示例。
