# Identity Twin Agent — task-permi-002 交付

**身份上下文构建 + 权限差集计算**

## 文件

| 文件 | 用途 |
|------|------|
| `identity_context.py` | 身份上下文构建器：角色-权限基线、数据密级、SoD 冲突检测 |
| `permission_delta.py` | 权限差集计算器 (CLI)：ADD/KEEP/DEMOTE/REMOVE 四分类 |
| `README.md` | 本文档 |

## 快速开始

### Demo C：转岗回收场景

```bash
cd shared/projects/proj-perminexus/workspace/identity

# 运行 Demo C：研发A组 → 支付核心组
python3 permission_delta.py \
    --subject EMP-1001 \
    --current-role DEV_ROLE \
    --target PAY_CORE_ROLE \
    --current-perms REPO_READ CI_READ
```

**预期输出**：

```
ACTION       PERMISSION          REASON
ADD          PAY_WRITE           PAY_WRITE 是 PAY_CORE_ROLE 基线权限，当前缺失，须新增授予
ADD          LEDGER_WRITE        LEDGER_WRITE 是 PAY_CORE_ROLE 基线权限，当前缺失，须新增授予
ADD          PROD_ADMIN          PROD_ADMIN 是 PAY_CORE_ROLE 基线权限，当前缺失，须新增授予
REMOVE       REPO_READ           REPO_READ 不在 PAY_CORE_ROLE 基线中（原 DEV_ROLE），转岗后应回收
REMOVE       CI_READ             CI_READ 不在 PAY_CORE_ROLE 基线中（原 DEV_ROLE），转岗后应回收

Summary: ADD=3 KEEP=0 DEMOTE=0 REMOVE=2
```

✅ 验收：DEV 权限 (REPO_READ/CI_READ) → REMOVE | PAY 权限 (PAY_WRITE/LEDGER_WRITE/PROD_ADMIN) → ADD

### JSON 输出

```bash
python3 permission_delta.py --json --subject EMP-1001 --current-role DEV_ROLE --target PAY_CORE_ROLE
```

输出结构化 JSON（含身份上下文）：

```json
{
  "subject": "EMP-1001",
  "current_role": "DEV_ROLE",
  "target_role": "PAY_CORE_ROLE",
  "delta": [
    {"permission": "LEDGER_WRITE", "action": "ADD", "reason": "..."},
    {"permission": "PAY_WRITE", "action": "ADD", "reason": "..."},
    {"permission": "PROD_ADMIN", "action": "ADD", "reason": "..."},
    {"permission": "CI_READ", "action": "REMOVE", "reason": "..."},
    {"permission": "REPO_READ", "action": "REMOVE", "reason": "..."}
  ],
  "context": {
    "data_level": "L2_INTERNAL",
    "target_data_level": "L4_HIGHLY_SENSITIVE",
    "sod_flags": [],
    "rank_extensions": ["cross_project_readonly"]
  }
}
```

### 其他场景

```bash
# 财务 → BI 转岗
python3 permission_delta.py --subject EMP-2002 --current-role FIN_ROLE --target BI_ROLE --current-perms FINANCE_READ INVOICE_CREATE

# 列出所有已知角色
python3 permission_delta.py --list-roles
```

## API 用法 (Python)

```python
from identity_context import build_context, compute_delta_from_context

# 构建身份上下文
emp = {
    "id": "EMP-1001", "name": "张研发",
    "department": "RND", "sub_group": "RND-A",
    "rank": "P7", "role": "DEV_ROLE",
    "permissions": ["REPO_READ", "CI_READ"],
}

ctx = build_context(emp, target_role="PAY_CORE_ROLE")
print(ctx.data_level)       # L2_INTERNAL
print(ctx.target_data_level) # L4_HIGHLY_SENSITIVE
print(ctx.sod_flags)         # []

# 计算差集
result = compute_delta_from_context(ctx)
for d in result["delta"]:
    print(f"{d['action']}: {d['permission']} — {d['reason']}")
```

## 能力清单

| 能力 | 说明 |
|------|------|
| **角色-权限基线** | 6 个角色 (BI/FIN/DEV/PAY_CORE/SEC/SALARY)，与 GraphRAG 制度图谱对齐 |
| **数据密级** | L1_PUBLIC → L4_HIGHLY_SENSITIVE，含权限变更审批策略 |
| **SoD 冲突检测** | SOD-01~06 硬性禁配规则自动检测 |
| **职级扩展** | P6/P7/P8 职级对应的权限扩展规则 |
| **差集四分类** | ADD (新增) / KEEP (保留) / DEMOTE (降级) / REMOVE (回收) |
| **DEMOTE 降级** | 写→读、管理→只读映射表（如 PROD_ADMIN → PROD_READONLY）|
| **外部数据兼容** | 支持加载 `data/` 目录的 JSON 基线（就绪后自动使用）|
| **CLI + API** | 命令行可直接运行，也可作为 Python 模块导入 |

## 与依赖的关系

- **task-permi-001 (数据基线)**：内置基线数据与 GraphRAG 制度图谱完全对齐。当 `data/` JSON 文件就绪后，`identity_context.py` 自动从外部 JSON 加载覆盖内置默认值。
- **risk-intel (task-permi-004)**：delta 输出可直接作为风险评分的输入。
- **execution-agent (task-permi-007)**：delta 分类 (ADD/KEEP/DEMOTE/REMOVE) 即为执行指令集。

## 后续集成点 (Demo C 全链路)

转岗场景 `task-permi-011` 将串联：
1. identity-twin 输出 delta → 2. risk-intel 评分 → 3. approval-orchestrator 编排审批 → 4. execution-agent 执行变更 → 5. audit-verifier 核验
