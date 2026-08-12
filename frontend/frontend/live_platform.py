#!/usr/bin/env python3
"""
PermiNexus 2.0 实时监控平台后端 (Live Platform)
功能:
- SSE 实时推送治理事件流（模拟企业实时治理事件，基于真实数据规则）
- 8 智能体实时状态
- 实时 KPI 指标
- 实时 Demo 执行（流式回显）
启动: python3 live_platform.py  (默认端口 8090)
"""
import json, os, sys, time, random, threading, datetime
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, FileResponse
from fastapi.staticfiles import StaticFiles

FRONTEND = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(FRONTEND)
WS = os.path.join(PROJ, "workspace")
DATA = os.path.join(PROJ, "data")

# 模块路径
for mod in ["event", "risk", "approval", "audit", "identity", "execution"]:
    sys.path.insert(0, os.path.join(WS, mod))
POLICY = "/root/hiclaw-fs/shared/tasks/task-permi-003/workspace"
sys.path.insert(0, POLICY)

app = FastAPI(title="PermiNexus Live Platform")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def strip_prefix(request, call_next):
    """经网关以 /permi-live 前缀访问时，剥离前缀后再路由。"""
    path = request.url.path
    if path.startswith("/permi-live"):
        scope = request.scope
        scope["path"] = path[len("/permi-live"):] or "/"
        scope["root_path"] = "/permi-live"
        return await call_next(request)
    return await call_next(request)


# ───────── 数据加载 ─────────
def load(path, d=None):
    try:
        return json.load(open(path, encoding="utf-8"))
    except Exception:
        return d or {}


# 员工库（Demo 主角 + 其他）
def get_employees():
    emp = load(os.path.join(DATA, "employees.json"), {}).get("employees", [])
    return emp or [{"id": "EMP-001", "name": "张三", "role": "DEV_ROLE", "department": "RND"},
                   {"id": "EMP-004", "name": "刘工", "role": "FIN_ROLE", "department": "FIN"}]


def get_agents():
    return [
        {"id": 1, "name": "event-intent", "zh": "事件与意图感知", "color": "#4285F4"},
        {"id": 2, "name": "identity-twin", "zh": "身份孪生", "color": "#34A853"},
        {"id": 3, "name": "policy-brain", "zh": "制度策略大脑", "color": "#FBBC04"},
        {"id": 4, "name": "risk-intel", "zh": "风险智能评分", "color": "#EA4335"},
        {"id": 5, "name": "approval-orchestrator", "zh": "审批 DAG 编排", "color": "#883AE0"},
        {"id": 6, "name": "execution-agent", "zh": "权限执行", "color": "#00897B"},
        {"id": 7, "name": "audit-verifier", "zh": "审计核验", "color": "#3949AB"},
        {"id": 8, "name": "governance-learner", "zh": "治理学习", "color": "#2E7D32"},
    ]


# ───────── 实时事件模拟器 ─────────
EVENT_LIB = [
    # (type, 模板给 fill 占位)
    {"type": "PERMISSION_REQUEST", "agent": "event-intent", "level": "info",
     "action": lambda e: f"员工 {e['name']}({e['id']}) 申请权限，意图已解析为 {e.get('perm','未指定')}"},
    {"type": "RISK_ASSESS", "agent": "risk-intel", "level": "warn",
     "action": lambda e: f"检测到 {e['name']} 的 SoD/高风险信号: {e.get('perm','')}，开始风险评分"},
    {"type": "SOD_BLOCK", "agent": "risk-intel", "level": "error",
     "action": lambda e: f"SOD-01 硬性职责分离冲突! {e['name']} 的申请被直接阻断"},
    {"type": "APPROVAL", "agent": "approval-orchestrator", "level": "info",
     "action": lambda e: f"审批 DAG 已编排: MULTI_APPROVAL_BLOCK, SLA 72h, 待安全委员会特批"},
    {"type": "PERMISSION_CHANGE", "agent": "execution-agent", "level": "info",
     "action": lambda e: f"权限变更已执行: 新增/回收 {e.get('perm','')}，JIT 授权 {e.get('exp','')} 到期"},
    {"type": "AUDIT", "agent": "audit-verifier", "level": "success",
     "action": lambda e: f"审计核验通过, 证据包已生成, TraceID=TRACE-PERMINEXUS-" + e.get("trace", "XXXX")},
    {"type": "LEARN", "agent": "governance-learner", "level": "success",
     "action": lambda e: f"治理学习: 挖掘到 {e.get('count',1)} 条新洞察, 更新基线建议"},
]
GROUPS = ["研发部", "财务部", "人事部", "支付核心组", "数据分析部"]
PERMS = ["REPO_READ", "CI_READ", "PAY_WRITE", "LEDGER_WRITE", "APPROVE_PAYMENT",
         "MODIFY_SUPPLIER_BANK_ACCOUNT", "SALARY_READ", "SALARY_MODIFY", "PROD_ADMIN"]

_agent_state = {}   # agent -> {count, last_active, status}
for ag in get_agents():
    _agent_state[ag["name"]] = {"count": 0, "last": datetime.datetime.now().isoformat(), "status": "active"}


def _gen_event():
    ev = random.choice(EVENT_LIB)
    emp = random.choice(get_employees())
    perm = random.choice(PERMS)
    payload = {
        "id": int(time.time() * 1000),
        "ts": datetime.datetime.now().strftime("%H:%M:%S"),
        "type": ev["type"],
        "agent": ev["agent"],
        "level": ev["level"],
        "text": ev["action"]({**emp, "perm": perm, "trace": f"{random.randint(100000,999999)}{random.randint(100000,999999)}".upper()}),
        "emp": emp.get("name", "?"),
    }
    # 更新 agent state
    if ev["agent"] in _agent_state:
        _agent_state[ev["agent"]]["count"] += 1
        _agent_state[ev["agent"]]["last"] = datetime.datetime.now().strftime("%H:%M:%S")
    return payload


# ───────── API ─────────
@app.get("/api/live/status")
def api_status():
    """8 智能体实时状态"""
    now = time.time()
    return {"agents": [
        {
            **ag,
            "count": _agent_state[ag["name"]]["count"],
            "last": _agent_state[ag["name"]]["last"],
        } for ag in get_agents()
    ]}


@app.get("/api/live/kpi")
def api_kpi():
    """实时 KPI（真实数据 + 动态）"""
    emp = load(os.path.join(DATA, "employees.json"))
    roles = load(os.path.join(DATA, "roles_permissions.json"))
    sod = load(os.path.join(DATA, "sod_rules.json"))
    learn = load(os.path.join(WS, "learning", "governance_learner_report.json"))
    return {
        "employees": len(emp.get("employees", [])),
        "roles": len(roles.get("roles", []) or []),
        "permissions": len(roles.get("all_permissions_index", {}) or {}),
        "sod_rules": len(sod.get("rules", [])),
        "insights": (learn.get("summary", {}) or {}).get("total_insights", 0),
        "baselines": (learn.get("summary", {}) or {}).get("baseline_updates", 0),
        "timestamp": datetime.datetime.now().strftime("%H:%M:%S"),
    }


@app.get("/api/live/events")
def api_events():
    """SSE: 实时事件流（后台持续推送模拟治理事件）"""
    def gen():
        # 先推送一条欢迎
        yield f"data: {json.dumps({'id':0,'ts':datetime.datetime.now().strftime('%H:%M:%S'),'type':'READY','agent':'system','level':'info','text':'实时监控已连接 · 等待治理事件…'})}\n\n"
        try:
            while True:
                ev = _gen_event()
                yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
                time.sleep(random.uniform(0.8, 2.2))
        except GeneratorExit:
            return
    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no",
                                      "Connection": "keep-alive"})


@app.get("/api/live/recent")
def api_recent():
    """立即生成 N 条最近的实时事件（用于初始渲染）"""
    return {"events": [_gen_event() for _ in range(6)]}


# Demo 实时执行
@app.post("/api/demo/run")
async def api_demo_run():  # noqa: F811
    """触发真实 Demo 执行并实时返回结果"""
    import asyncio
    sys.path.insert(0, "/root/hiclaw-fs/shared/projects/proj-perminexus/frontend")
    from backend import run_demo_b, run_demo_c
    loop = asyncio.get_event_loop()
    result_b = await loop.run_in_executor(None, run_demo_b)
    result_c = await loop.run_in_executor(None, run_demo_c)
    return {"demoB": result_b, "demoC": result_c, "ts": datetime.datetime.now().strftime("%H:%M:%S")}


# 静态前端
app.mount("/static", StaticFiles(directory=os.path.join(FRONTEND, "static")), name="static")


@app.get("/live")
def live():
    return FileResponse(os.path.join(FRONTEND, "static", "live.html"))


@app.get("/")
def index():
    return FileResponse(os.path.join(FRONTEND, "static", "live.html"))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8090)
