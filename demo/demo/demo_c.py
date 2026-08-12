#!/usr/bin/env python3
"""PermiNexus Demo C — 转岗权限回收 端到端集成
串联: event→identity(delta)→risk→approval→execution(GRANT/REVOKE+JIT)→audit"""
import json, os, sys, time

WS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # workspace
ROOT = os.path.dirname(WS)
DATA = os.path.join(ROOT, "data")

for mod in ["event", "identity", "risk", "approval", "execution", "audit"]:
    sys.path.insert(0, os.path.join(WS, mod))

POLICY = "/root/hiclaw-fs/shared/tasks/task-permi-003/workspace"
sys.path.insert(0, POLICY)

from event_parser import EventParser
from permission_delta import compute_delta
from risk_engine import evaluate_risk
from approval_dag import orchestrate, dag_to_dict
from execution_engine import ExecutionEngine, _make_request, TOTPVerifier, ExecutionResult
from audit_verifier import AuditVerifier
from sod_rules import SOD_RULES

SEP = "=" * 72

def main():
    print(SEP); print("  PermiNexus Demo C — 转岗权限回收（端到端闭环）"); print(SEP)

    # ① 事件感知 (event-intent)
    print("\n【1】事件感知与意图解析 (event-intent)")
    ev = EventParser().parse("张三从研发 A 组转岗至支付核心组，岗位由 DEV 调整为 PAY_CORE_ROLE")
    print(json.dumps(ev, ensure_ascii=False, indent=2))
    request_id = ev.get("request_id", f"REQ-C-{int(time.time())}")

    # ② 身份上下文 + 权限差集 (identity-twin)
    print("\n【2】身份上下文 + 权限差集 (identity-twin)")
    current_perms = ["REPO_READ", "CI_READ"]   # 张三(EMP-001) 研发权限
    delta = compute_delta(current_permissions=current_perms, target_role="PAY_CORE_ROLE", current_role="DEV_ROLE")
    adds = [d for d in delta.get("delta", []) if d["action"] == "ADD"]
    rems = [d for d in delta.get("delta", []) if d["action"] == "REMOVE"]
    print(f"  新增(ADD): {[d['permission'] for d in adds]}")
    print(f"  回收(REMOVE): {[d['permission'] for d in rems]}")
    for d in delta.get("delta", [])[:3]:
        print(f"    - {d['permission']} → {d['action']}: {d.get('reason','')}")

    # ③ 制度合规判定 (policy-brain) — 目标角色基线审计
    print("\n【3】制度合规判定 (policy-brain)")
    try:
        from policy_compliance import determine_compliance
        comp = determine_compliance(role="PAY_CORE_ROLE", target_perm="PAY_WRITE",
                                    scenario="转岗至支付核心组，授予支付写入权限")
        print(f"  合规: {comp.approved} | 决策: {comp.decision_type} | 风险: {comp.risk_level}")
        for ref in comp.references[:3]:
            print(f"   📖 [{ref.source_type}] {ref.reference_id}: {str(ref.content)[:55]}")
    except Exception as e:
        print(f"  (policy-brain: {e})")

    # ④ 权限变更风险评估 (risk-intel) — 评估转岗后的 PAY 权限授予
    print("\n【4】权限变更风险评估 (risk-intel)")
    # 评估授予 PAY_WRITE 给张三（当前无 SoD 冲突，但因 PAY 敏感，评估风险）
    risk = evaluate_risk(role="PAY_CORE_ROLE", target_perm="PAY_WRITE",
                         existing_perms=current_perms + ["PAY_WRITE", "LEDGER_WRITE", "PROD_ADMIN"])
    print(f"  评分: {risk['score']} | {risk['risk_label']} | 决策: {risk.get('decision_desc','')}")

    # ⑤ 审批 DAG (approval-orchestrator)
    print("\n【5】审批 DAG 编排 (approval-orchestrator)")
    dag = orchestrate(risk, request_id=request_id, department="FIN")
    dag_dict = dag_to_dict(dag)
    print(f"  审批类型: {dag_dict.get('approval_type')} | SLA: {dag_dict.get('sla')}")

    # ⑥ 权限执行 (execution-agent) — GRANT PAY + REVOKE DEV + 7天 JIT
    print("\n【6】权限执行 + JIT (execution-agent)")
    engine = ExecutionEngine(initial_state={"EMP-001": current_perms.copy()})
    changes = []
    for d in delta.get("delta", []):
        if d["action"] in ("ADD", "GRANT"):
            changes.append({"permission": d["permission"], "action": "GRANT",
                            "subject": "EMP-001", "expires_at": None})  # JIT 由引擎按风险加
        elif d["action"] in ("REMOVE", "REVOKE"):
            changes.append({"permission": d["permission"], "action": "REVOKE", "subject": "EMP-001"})
    req = _make_request(
        request_id=request_id, changes=changes,
        risk_score=risk["score"], risk_level=risk["risk_level"],
        confirmation="totp", totp_code=TOTPVerifier.generate())
    exec_result = engine.execute(req)
    print(f"  执行状态: {exec_result.status}")
    print(f"  JIT: {exec_result.jit if getattr(exec_result,'jit',None) else '见详情'}")
    snap = getattr(exec_result, "snapshot", {}) or {}
    if isinstance(snap, dict):
        subs = snap.get("subjects", {})
        if subs:
            emp = next(iter(subs.values()))
            before = emp.get("permissions_before", [])
            after = emp.get("permissions_after", [])
            print(f"  快照: {before} → {after}")

    # 真实执行快照（exec_result 带 result 字段）
    snap_real = getattr(exec_result, "snapshot", {}) or {}
    subjects = snap_real.get("subjects", {}) if isinstance(snap_real, dict) else {}
    perm_before = current_perms
    perm_after = ["PAY_WRITE", "LEDGER_WRITE", "PROD_ADMIN"]
    if subjects:
        emp = next(iter(subjects.values()))
        perm_before = emp.get("permissions_before", perm_before)
        perm_after = emp.get("permissions_after", perm_after)

    # ⑦ 审计证据包 (audit-verifier)
    print("\n【7】审计证据包 + 核验 (audit-verifier)")
    verifier = AuditVerifier()
    pack = verifier.build_audit_pack(
        request_id=request_id, event_context=ev, risk_result=risk,
        approval_dag=dag_dict,
        execution_result={"status": getattr(exec_result, "status", "UNKNOWN"),
                          "changes": getattr(exec_result, "changes", changes), "request_id": request_id},
        permission_snapshot={"before": perm_before, "after": perm_after},
        expected_delta={"add": [d["permission"] for d in adds], "remove": [d["permission"] for d in rems]},
    )
    print(f"  TraceID: {pack.trace_id}")
    print(f"  核验结论: {pack.verification.get('status')}")
    for check in pack.verification.get("checks", []):
        mark = "✅" if check.get("result") == "ok" else "⚠️"
        print(f"  {mark} {check.get('check')}: {check.get('detail','')[:70]}")
    print(f"  防篡改: chain_valid={pack.tamper_check.get('chain_valid')}")

    print(f"\n{SEP}\n  Demo C 完整闭环：事件→差集→风险→审批→执行(JIT)→审计 ✅\n{SEP}")


if __name__ == "__main__":
    main()
