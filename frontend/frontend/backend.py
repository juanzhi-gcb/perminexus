#!/usr/bin/env python3
"""
PermiNexus 2.0 治理可视化 Dashboard — FastAPI 后端
提供 8 智能体架构、Demo B/C 真实流程、风险因子、审批 DAG、审计链、KPI 数据 API。
启动: uvicorn backend:app --host 0.0.0.0 --port 8081
"""
import json, os, sys, datetime

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

# 项目路径
FRONTEND_DIR = os.path.dirname(os.path.abspath(__file__))
PROJ_DIR = os.path.dirname(FRONTEND_DIR)                      # proj-perminexus
WS = os.path.join(PROJ_DIR, "workspace")
DATA = os.path.join(PROJ_DIR, "data")
POLICY = "/root/hiclaw-fs/shared/tasks/task-permi-003/workspace"

# 加入模块路径
for mod in ["event", "risk", "approval", "audit", "identity", "execution", "learning"]:
    sys.path.insert(0, os.path.join(WS, mod))
sys.path.insert(0, POLICY)

app = FastAPI(title="PermiNexus 2.0 Governance Dashboard")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def strip_prefix(request, call_next):
    """当经网关以 /permi-dash 前缀访问时，剥离该前缀后再路由。"""
    from starlette.responses import Response
    path = request.url.path
    if path.startswith("/permi-dash"):
        scope = request.scope
        scope["path"] = path[len("/permi-dash"):] or "/"
        scope["root_path"] = "/permi-dash"
        response = await call_next(request)
        return response
    return await call_next(request)


# ───────────── 数据加载 ─────────────
def load_json(path, default=None):
    try:
        return json.load(open(path, encoding="utf-8"))
    except Exception:
        return default or {}


def get_agents():
    """8 智能体元数据"""
    return [
        {"id": 1, "name": "event-intent", "zh": "事件与意图感知", "desc": "解析治理事件为结构化意图",
         "color": "#4285F4"},
        {"id": 2, "name": "identity-twin", "zh": "身份孪生上下文", "desc": "身份上下文构建与权限差集",
         "color": "#34A853"},
        {"id": 3, "name": "policy-brain", "zh": "制度策略大脑", "desc": "制度检索 RAG / GraphRAG 图谱推理",
         "color": "#FBBC04"},
        {"id": 4, "name": "risk-intel", "zh": "风险智能评分", "desc": "SoD/数据密级/敏感度动态评分",
         "color": "#EA4335"},
        {"id": 5, "name": "approval-orchestrator", "zh": "审批 DAG 编排", "desc": "动态审批链路编排",
         "color": "#883AE0"},
        {"id": 6, "name": "execution-agent", "zh": "权限执行", "desc": "执行 + JIT + 幂等 + 回滚",
         "color": "#00897B"},
        {"id": 7, "name": "audit-verifier", "zh": "审计核验", "desc": "审计证据包 + SHA-256 哈希链",
         "color": "#3949AB"},
        {"id": 8, "name": "governance-learner", "zh": "治理学习", "desc": "模式挖掘 + 基线优化建议",
         "color": "#2E7D32"},
    ]


def run_demo_b():
    """调用 demo_b 真实逻辑，返回结构化结果"""
    from event_parser import EventParser
    from risk_engine import evaluate_risk
    from approval_dag import orchestrate, dag_to_dict, dag_to_ascii
    from audit_verifier import AuditVerifier

    ev = EventParser().parse("财务部刘工申请 APPROVE_PAYMENT 权限，因为他要处理供应商付款审批")
    existing = ["FINANCE_READ", "INVOICE_CREATE", "MODIFY_SUPPLIER_BANK_ACCOUNT"]
    risk = evaluate_risk(role="FIN_ROLE", target_perm="APPROVE_PAYMENT", existing_perms=existing)

    # 制度判定
    policy = {}
    try:
        from policy_compliance import determine_compliance
        comp = determine_compliance(role="FIN_ROLE", target_perm="APPROVE_PAYMENT",
                                    scenario="财务员工申请付款审批权限")
        policy = {
            "approved": comp.approved, "decision": comp.decision_type,
            "risk": comp.risk_level,
            "references": [{"type": r.source_type, "id": r.reference_id,
                            "content": str(r.content)[:70]} for r in comp.references[:4]],
        }
    except Exception as e:
        policy = {"error": str(e)}

    dag = orchestrate(risk, request_id=ev.get("request_id"), department="FIN")
    dag_dict = dag_to_dict(dag)
    try:
        dag_ascii = dag_to_ascii(dag)
    except Exception:
        dag_ascii = ""

    verifier = AuditVerifier()
    pack = verifier.build_audit_pack(
        request_id=ev.get("request_id"), event_context=ev, risk_result=risk,
        approval_dag=dag_dict,
        execution_result={"status": "BLOCKED", "request_id": ev.get("request_id")},
        permission_snapshot={"before": existing, "after": existing},
        expected_delta={"action": "BLOCK", "permission": "APPROVE_PAYMENT"},
    )

    return {
        "event": {"type": ev.get("event_type"), "subject": ev.get("subject"),
                  "resource": ev.get("resource"), "request_id": ev.get("request_id")},
        "policy": policy,
        "risk": {"score": risk["score"], "level": risk["risk_level"],
                 "label": risk["risk_label"], "decision": risk.get("decision_desc",""),
                 "is_blocked": risk.get("is_blocked"),
                 "factors": risk.get("reasons", []), "sod_conflicts": risk.get("sod_conflicts", [])},
        "approval": {"type": dag_dict.get("approval_type"), "sla": dag_dict.get("sla"),
                     "confirmation": dag_dict.get("confirmation"),
                     "block_reason": dag_dict.get("block_reason", ""), "ascii": dag_ascii},
        "audit": {"trace_id": pack.trace_id, "status": pack.verification.get("status"),
                  "checks": pack.verification.get("checks", []),
                  "tamper": pack.tamper_check, "evidence": list(pack.evidence.keys()) if hasattr(pack, "evidence") else []},
    }


def run_demo_c():
    """调用 demo_c 真实逻辑"""
    import time
    from event_parser import EventParser
    from permission_delta import compute_delta
    from risk_engine import evaluate_risk
    from approval_dag import orchestrate, dag_to_dict
    from execution_engine import ExecutionEngine, _make_request, TOTPVerifier
    from audit_verifier import AuditVerifier

    ev = EventParser().parse("张三从研发 A 组转岗至支付核心组，岗位由 DEV 调整为 PAY_CORE_ROLE")
    request_id = ev.get("request_id", f"REQ-C-{int(time.time())}")
    current_perms = ["REPO_READ", "CI_READ"]
    delta = compute_delta(current_permissions=current_perms, target_role="PAY_CORE_ROLE", current_role="DEV_ROLE")
    adds = [d["permission"] for d in delta.get("delta", []) if d["action"] in ("ADD", "GRANT")]
    rems = [d["permission"] for d in delta.get("delta", []) if d["action"] in ("REMOVE", "REVOKE")]

    risk = evaluate_risk(role="PAY_CORE_ROLE", target_perm="PAY_WRITE",
                         existing_perms=current_perms + ["PAY_WRITE", "LEDGER_WRITE", "PROD_ADMIN"])
    dag = orchestrate(risk, request_id=request_id, department="FIN")
    dag_dict = dag_to_dict(dag)

    engine = ExecutionEngine(initial_state={"EMP-001": current_perms.copy()})
    changes = []
    for d in delta.get("delta", []):
        if d["action"] in ("ADD", "GRANT"):
            changes.append({"permission": d["permission"], "action": "GRANT", "subject": "EMP-001", "expires_at": None})
        elif d["action"] in ("REMOVE", "REVOKE"):
            changes.append({"permission": d["permission"], "action": "REVOKE", "subject": "EMP-001"})
    req = _make_request(request_id=request_id, changes=changes, risk_score=risk["score"],
                        risk_level=risk["risk_level"], confirmation="totp",
                        totp_code=TOTPVerifier.generate())
    exec_result = engine.execute(req)

    snap = getattr(exec_result, "snapshot", {}) or {}
    before, after = current_perms, []
    if isinstance(snap, dict):
        subs = snap.get("subjects", {})
        if subs:
            emp = next(iter(subs.values()))
            before = emp.get("permissions_before", current_perms)
            after = emp.get("permissions_after", [])

    verifier = AuditVerifier()
    pack = verifier.build_audit_pack(
        request_id=request_id, event_context=ev, risk_result=risk, approval_dag=dag_dict,
        execution_result={"status": getattr(exec_result, "status", "UNKNOWN"),
                          "changes": getattr(exec_result, "changes", changes), "request_id": request_id},
        permission_snapshot={"before": before, "after": after},
        expected_delta={"add": adds, "remove": rems})

    return {
        "event": {"type": ev.get("event_type"), "subject": ev.get("subject"), "request_id": request_id},
        "identity": {"adds": adds, "rems": rems, "delta": len(delta.get("delta", []))},
        "risk": {"score": risk["score"], "level": risk["risk_level"], "label": risk["risk_label"]},
        "approval": {"type": dag_dict.get("approval_type"), "sla": dag_dict.get("sla")},
        "execution": {"status": getattr(exec_result, "status", ""),
                      "jit": getattr(exec_result, "jit", {}),
                      "before": before, "after": after},
        "audit": {"trace_id": pack.trace_id, "status": pack.verification.get("status"),
                  "checks": pack.verification.get("checks", []),
                  "tamper": pack.tamper_check},
    }


def get_kpi():
    """KPI 指标（读真实数据 + 学习报告）"""
    emp = load_json(os.path.join(DATA, "employees.json"))
    roles = load_json(os.path.join(DATA, "roles_permissions.json"))
    sod = load_json(os.path.join(DATA, "sod_rules.json"))
    learn = load_json(os.path.join(WS, "learning", "governance_learner_report.json"))
    al = load_json(os.path.join(WS, "learning", "audit_learning_report.json"))

    return {
        "data_scale": {
            "employees": len(emp.get("employees", [])),
            "roles": len(roles.get("roles", []) or []),
            "permissions": len(roles.get("all_permissions_index", {}) or {}),
            "sod_rules": len(sod.get("rules", [])),
        },
        "governance_learning": {
            "insights": (learn.get("summary", {}) or {}).get("total_insights", 0),
            "baseline_updates": (learn.get("summary", {}) or {}).get("baseline_updates", 0),
            "sod_risks": (learn.get("summary", {}) or {}).get("sod_risks", 0),
        },
        "audit_learning": {
            "signals": (al.get("summary", {}) or {}).get("total_signals", 0),
            "insights": (al.get("summary", {}) or {}).get("total_insights", 0),
            "baseline_updates": (al.get("summary", {}) or {}).get("baseline_updates", 0),
            "assertions": f"{(al.get('summary', {}) or {}).get('closure_assertions_passed', 0)}/{(al.get('summary', {}) or {}).get('closure_assertions_total', 0)}",
        },
        "generated_at": datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC"),
    }


# ───────────── API 路由 ─────────────
@app.get("/api/overview")
def api_overview():
    return {"agents": get_agents(), "title": "PermiNexus 2.0", "kpi": get_kpi()}


@app.get("/api/demo/b")
def api_demo_b():
    try:
        return run_demo_b()
    except Exception as e:
        return {"error": str(e)}


@app.get("/api/demo/c")
def api_demo_c():
    try:
        return run_demo_c()
    except Exception as e:
        return {"error": str(e)}


@app.get("/api/kpi")
def api_kpi():
    return get_kpi()


# 静态前端
app.mount("/static", StaticFiles(directory=os.path.join(FRONTEND_DIR, "static")), name="static")


@app.get("/")
def index():
    return FileResponse(os.path.join(FRONTEND_DIR, "static", "index.html"))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8081)
