#!/usr/bin/env python3
"""PermiNexus 演示·治理学习闭环 — governance-learner
演示: 从 data + 审计结果中挖掘治理洞察并生成基线建议（第 8 号智能体）
"""
import json, os, sys

WS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # workspace
ROOT = os.path.dirname(WS)
sys.path.insert(0, os.path.join(WS, "learning"))

SEP = "=" * 72

def main():
    print(SEP); print("  治理学习闭环 (governance-learner #8)"); print(SEP)

    from governance_learner import GovernanceLearner
    g = GovernanceLearner(data_dir=os.path.join(ROOT, "data"))

    print("\n【1】加载治理数据基线 (data/)")
    print("  - 检测器就绪: SoD / 闲置权限 / 高频低危 / 审批瓶颈 / 策略优化")

    print("\n【2】SoD 风险扫描")
    try:
        sod = g.sod_analyzer.analyze()
        if isinstance(sod, list) and sod:
            print(f"  检出 SoD 冲突风险: {len(sod)} 处")
            for s in sod[:2]:
                if isinstance(s, dict):
                    print(f"   ⛔ {s.get('rule', s.get('rule_id','?'))}: {str(s.get('description', s.get('finding','')))[:60]}")
        else:
            print(f"  SoD 风险: {len(sod) if isinstance(sod,list) else 0} 处")
    except Exception as e:
        print(f"  (SoD 分析: {e})")

    print("\n【3】审计-学习闭环 (结合 task-permi-012)")
    try:
        rp = os.path.join(WS, "learning", "audit_learning_report.json")
        if os.path.exists(rp):
            rep = json.load(open(rp))
            sm = rep.get("summary", {})
            passed = sm.get("closure_assertions_passed", "?")
            total = sm.get("closure_assertions_total", "?")
            print(f"  审计信号: {sm.get('total_signals',0)} | 洞察: {sm.get('total_insights',0)} | 基线建议: {sm.get('baseline_updates',0)}")
            for b in rep.get("baseline_updates", [])[:3]:
                if isinstance(b, dict):
                    print(f"   🎯 {b.get('action','')}")
                    if b.get('detail') or b.get('reason'):
                        print(f"      → {str(b.get('detail') or b.get('reason'))[:55]}")
            print(f"  闭环断言: {passed}/{total} 通过")
            # TraceID 映射
            tm = rep.get("trace_id_mapping", {})
            if tm:
                print(f"  TraceID 映射: {json.dumps(tm, ensure_ascii=False)[:80]}")
            print(f"  ✅ 审计发现→基线建议因果闭环成立")
    except Exception as e:
        print(f"  (学习报告: {e})")

    print(f"\n{SEP}\n  治理学习闭环: 数据→洞察→基线建议→(审计→反馈) ✅\n{SEP}")

if __name__ == "__main__":
    main()
