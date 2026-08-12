#!/usr/bin/env python3
"""PermiNexus Demo B — SoD 冲突阻断 端到端集成
串联 6 模块: event-intent → policy-brain → risk-intel → approval-orchestrator → audit-verifier
(blocked 场景无身份差集/执行，identity/execution 在 Demo C 展示)
"""
import json, os, sys

WS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # workspace
ROOT = os.path.dirname(WS)
POLICY = "/root/hiclaw-fs/shared/tasks/task-permi-003/workspace"

for mod in ["event", "risk", "approval", "audit"]:
    sys.path.insert(0, os.path.join(WS, mod))
sys.path.insert(0, POLICY)

from event_parser import EventParser
from risk_engine import evaluate_risk
from approval_dag import orchestrate, dag_to_dict, dag_to_ascii
from audit_verifier import AuditVerifier
from policy_compliance import determine_compliance

SEP = "=" * 72

def pstep(n, title):
    print(f"\n【{n}】{title}")
    print("-" * 60)

def main():
    print(SEP); print("  PermiNexus Demo B — SoD 冲突阻断（端到端闭环）"); print(SEP)

    # ① 事件感知 (event-intent)
    pstep(1, "事件感知与意图解析 (event-intent)")
    ev = EventParser().parse("财务部刘工申请 APPROVE_PAYMENT 权限，因为他要处理供应商付款审批")
    print(f"  事件类型: {ev.get('event_type')} | 主体: {ev.get('subject')} | 申请权限: {ev.get('resource')}")

    # ② 制度合规判定 (policy-brain) — 真实知识库 + GraphRAG 社区报告
    pstep(2, "制度合规判定 (policy-brain)")
    try:
        comp = determine_compliance(role="FIN_ROLE", target_perm="APPROVE_PAYMENT",
                                    scenario="财务员工申请付款审批权限")
        print(f"  合规: {comp.approved} | 决策: {comp.decision_type} | 风险: {comp.risk_level}")
        for ref in comp.references[:4]:
            print(f"   📖 [{ref.source_type}] {ref.reference_id}: {str(ref.content)[:55]}")
        print(f"   ⚠ 制度判定为'{comp.decision_type}'（基于岗位基线，未纳入调用方已有权限的SoD维度，由下方 risk-intel 补齐）")
    except Exception as e:
        print(f"  (policy-brain: {e})")

    # ③ 风险评分 + SoD 检测 (risk-intel)
    pstep(3, "风险评分 + SoD 冲突检测 (risk-intel)")
    existing = ["FINANCE_READ", "INVOICE_CREATE", "MODIFY_SUPPLIER_BANK_ACCOUNT"]
    risk = evaluate_risk(role="FIN_ROLE", target_perm="APPROVE_PAYMENT", existing_perms=existing)
    print(f"  评分: {risk['score']} | {risk['risk_label']} | 决策: {risk['decision_desc']}")
    for sod in risk.get("sod_conflicts", []):
        print(f"   ⛔ SoD 冲突: {sod['rule']} ({sod['pair'][0]} vs {sod['pair'][1]}) — {sod['severity']}")

    # ④ 审批 DAG (approval-orchestrator) — 基于真实 risk
    pstep(4, "审批 DAG 编排 (approval-orchestrator)")
    dag = orchestrate(risk, request_id=ev.get("request_id"), department="FIN")
    dag_dict = dag_to_dict(dag)
    print(f"  审批类型: {dag_dict.get('approval_type')} | SLA: {dag_dict.get('sla')} | 确认: {dag_dict.get('confirmation')}")
    print(dag_to_ascii(dag))

    # ⑤ 审计证据包 (audit-verifier) — 阻断场景
    pstep(5, "审计证据包 + 核验 (audit-verifier)")
    verifier = AuditVerifier()
    pack = verifier.build_audit_pack(
        request_id=ev.get("request_id"),
        event_context=ev,
        risk_result=risk,
        approval_dag=dag_dict,
        execution_result={"status": "BLOCKED", "reason": risk.get("decision_desc"),
                           "request_id": ev.get("request_id"), "ts": None},
        permission_snapshot={"before": existing, "after": existing},
        expected_delta={"action": "BLOCK", "permission": "APPROVE_PAYMENT"},
    )
    print(f"  TraceID: {pack.trace_id}")
    print(f"  核验结论: {pack.verification.get('status')}")
    for check in pack.verification.get("checks", []):
        mark = "✅" if check.get("result") == "ok" else "⚠️"
        print(f"   {mark} {check.get('check')}: {check.get('detail','')[:60]}")
    print(f"  防篡改: chain_valid={pack.tamper_check.get('chain_valid')}, mismatches={pack.tamper_check.get('mismatches')}")

    print(f"\n{SEP}\n  Demo B 完整闭环: 事件→制度→风险(SoD阻断)→审批(多方阻断)→审计 ✅\n{SEP}")


if __name__ == "__main__":
    main()
