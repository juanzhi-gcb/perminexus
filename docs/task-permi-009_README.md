# task-permi-009 — 治理学习：模式挖掘 + 基线建议

**负责人**：governance-learner
**目标**：分析权限治理数据，挖掘高频低风险模式/闲置权限/审批瓶颈，提出策略优化建议（人工确认后生效）。

## 背景
- 治理链路的输入数据在 data/（task-permi-001：当前权限分配、角色基线、SoD 规则）。
- 审计结果（task-permi-008）和审批记录（task-permi-006）可作为学习素材。

## 任务内容
实现治理学习引擎：
输入：权限分配数据 + 审批/审计历史（可从 data/ 和简单的历史事件模拟）。
输出：治理洞察与策略优化建议。

### 核心分析
1. **闲置权限检测**：找出长期未被使用的权限（可分角色分析），建议回收（least privilege）
2. **高频低风险模式**：识别 <30 分自动执行的低风险申请模式，评估是否可纳入基线（推进自动化）
3. **SoD 风险分析**：统计当前权限分配中的潜在 SoD 冲突（current_assignments 里故意埋的违规项），评估风险暴露面
4. **审批瓶颈识别**：分析高风险申请比例，识别是否存在频繁需人工审批的"卡点"权限
5. **策略优化建议**：汇总为可执行的治理基线建议（人工确认后生效）

### 输出格式
```json
{
  "report_id": "...",
  "period": "2026-08",
  "insights": [
    {
      "type": "IDLE_PERMISSION | HIGH_FREQ_LOW_RISK | SOD_RISK | APPROVAL_BOTTLENECK",
      "subject/role": "...",
      "permission": "...",
      "significance": "高/中/低",
      "finding": "..." ,
      "suggestion": "..."
    }
  ],
  "baseline_updates": [{"permission": "...", "action": "纳入自动基线|回收|保留", "reason": "..."}]
}
```

## 交付
输出到 `shared/projects/proj-perminexus/workspace/learning/`：
- `governance_learner.py` —— 治理学习主程序（CLI 可运行）
- `README.md` —— 用法 + 分析示例

## 验收
- 能从 data/current_assignments.json 检测出至少 2 处闲置权限或 SoD 风险（应命中 task-permi-001 故意埋的违规点）
- 能输出"高频低风险模式 → 建议纳入自动基线"的优化建议
- 结果分类型、可解释、附建议

完成后 @manager 汇报，附代码 + 分析示例。
