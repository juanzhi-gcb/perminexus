# PermiNexus 2.0 治理可视化 Dashboard（前端）

项目新增的**可视化 Web 前端**（方案 A：轻量单页 + FastAPI 后端）。

## 对外访问
- **网关 URL**：`http://aigw-local.hiclaw.io:8080/permi-dash`（已发布到 Higress 网关）
- 直接访问（容器内）：`http://172.18.0.2:8081/`

## 功能
| 模块 | 说明 |
|------|------|
| **8 智能体架构** | 8 个 Agent 卡片，含职责描述与配色 |
| **KPI 指标墙** | 数据规模（10员工/6角色/29权限/6 SoD）+ 治理学习洞察 + 闭环断言 |
| **Demo B 展示** | SoD 冲突阻断全流程：事件→制度→风险(100分)→审批DAG(阻断)→审计PASS，含风险因子条形图、审批DAG、审计检查表 |
| **Demo C 展示** | 转岗回收全流程：事件→身份差集→风险(65)→审批→执行(JIT)→审计，含权限变更前后快照 |

## 技术栈
- **后端**：FastAPI（`backend.py`），复用各模块真实函数（run_demo_b / run_demo_c / get_kpi）
- **前端**：单页原生 HTML/CSS/JS（`static/index.html`），内联样式，无外部依赖 + 调后端 API
- **网关**：Higress，route `permi-dash-route` → service-source `permi-dash`（172.18.0.2:8081）

## 启动
```bash
cd frontend
python3 -m uvicorn backend:app --host 0.0.0.0 --port 8081
```

## 文件
```
frontend/
├── backend.py          # FastAPI 后端（数据 API + 前缀中间件）
└── static/
    └── index.html      # 单页前端（8智能体 + Demo B/C + KPI）
```

## 说明
- 前端所有数据来自**真实模块运行**（event/identity/policy/risk/approval/execution/audit/learning），非 mock。
- 网关前缀 `/permi-dash` 由后端中间件剥离，前端 JS 自动感知前缀构造 API 路径。
- 重启后需重新发布网关 service-source/route（见发布记录）。
