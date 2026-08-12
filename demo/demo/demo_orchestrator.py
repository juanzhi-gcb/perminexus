#!/usr/bin/env python3
# PermiNexus 2.0 端到端演示总入口
# 运行: python3 demo_orchestrator.py            -> Demo B + Demo C + 治理学习
#       python3 demo_orchestrator.py b          -> 仅 Demo B (SoD 冲突阻断)
#       python3 demo_orchestrator.py c          -> 仅 Demo C (转岗权限回收)
#       python3 demo_orchestrator.py l          -> 仅治理学习闭环
import os
import sys
import subprocess

BASE = os.path.dirname(os.path.abspath(__file__))
SEP = "=" * 72


def _run(script):
    subprocess.run([sys.executable, os.path.join(BASE, script)], check=False)


def run_demo_b():
    print("\n%s" % SEP)
    print("  >> Demo 1/3: SoD 冲突阻断 (涉及 event/policy/risk/approval/audit)")
    print("%s" % SEP)
    _run("demo_b.py")


def run_demo_c():
    print("\n%s" % SEP)
    print("  >> Demo 2/3: 转岗权限回收 (涉及 event/identity/policy/risk/approval/execution/audit)")
    print("%s" % SEP)
    _run("demo_c.py")


def run_learning():
    print("\n%s" % SEP)
    print("  >> Demo 3/3: 治理学习闭环 (governance-learner + audit-learning)")
    print("%s" % SEP)
    _run("demo_learning.py")


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "all"
    print(SEP)
    print("  PermiNexus 2.0 - Agentic IGA 自主治理中枢 · 端到端演示")
    print("  闭环: 感知 -> 理解 -> 判定 -> 审批 -> 执行 -> 审计 -> 学习")
    print("  8 智能体全覆盖")
    print(SEP)
    if mode in ("all", "b"):
        run_demo_b()
    if mode in ("all", "c"):
        run_demo_c()
    if mode in ("all", "l"):
        run_learning()
    print("\n%s" % SEP)
    print("  全部演示完成, 详细说明见 demo_README.md")
    print("%s" % SEP)


if __name__ == "__main__":
    main()
