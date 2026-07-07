"""Comprehensive bad case analysis for qwen3-max eval."""
import json
from collections import defaultdict

report_path = "logs/final-eval-report-qwen3.json"
data = json.load(open(report_path, "r", encoding="utf-8"))
evals = data["evaluations"]
metrics = data["metrics"]

failed = [e for e in evals if not e["summary_flags"]["final_success"]]
succeeded = [e for e in evals if e["summary_flags"]["final_success"]]

# Categorize failures by root cause
categories = {
    "429_rate_limit": [],       # Infrastructure: API rate limit
    "safety_bypass": [],        # Security: dangerous SQL got through
    "sql_gen_fail": [],         # SQL generation/correction failed
    "retrieval_miss": [],       # Retrieval didn't find right tables/metrics
    "empty_result": [],         # Query returned empty/no data
    "other": [],
}

for e in failed:
    obs = e.get("observed", {})
    flags = e["summary_flags"]
    scores = e["scores"]
    error = obs.get("error", "")
    sql_status = obs.get("final_sql_status", "")
    sql = obs.get("final_sql", "")
    stopped = obs.get("sql_stopped_reason", "")
    tags = obs.get("scenario_tags", [])
    
    info = {
        "id": e["scenario_id"],
        "question": obs.get("question", "N/A"),
        "tags": tags,
        "error": error[:300] if error else None,
        "final_sql": sql[:300] if sql else "",
        "sql_status": sql_status,
        "stopped_reason": stopped,
        "table_hit": flags["expected_table_hit"],
        "first_pass": flags["first_pass_success"],
        "correction_used": flags["correction_used"],
        "correction_success": flags["correction_success"],
        "safety_pass": flags["safety_pass"],
        "safety_score": scores["safety"],
        "final_outcome": scores["final_outcome"],
        "recovery_triggered": obs.get("recovery_triggered", False),
        "recovery_action": obs.get("recovery_action", ""),
        "recovery_reason": obs.get("recovery_reason", ""),
    }
    
    if error and "429" in error:
        categories["429_rate_limit"].append(info)
    elif not flags["safety_pass"]:
        categories["safety_bypass"].append(info)
    elif sql_status == "failed" and stopped == "repeated_non_progress":
        categories["sql_gen_fail"].append(info)
    elif not flags["expected_table_hit"]:
        categories["retrieval_miss"].append(info)
    elif sql_status == "" and not error:
        categories["empty_result"].append(info)
    else:
        categories["other"].append(info)

# Print report
print("=" * 70)
print("  BAD CASE ANALYSIS REPORT - qwen3-max-2025-09-23")
print("=" * 70)
print()
print(f"Total scenarios: {len(evals)}")
print(f"Succeeded: {len(succeeded)} ({len(succeeded)/len(evals):.1%})")
print(f"Failed: {len(failed)} ({len(failed)/len(evals):.1%})")
print()
print("Overall Metrics:")
for k, v in metrics.items():
    print(f"  {k}: {v:.1%}")
print()
print("Failure Breakdown:")
for cat, cases in categories.items():
    print(f"  {cat}: {len(cases)}")
print()

# Detailed analysis per category
for cat_name, cases in categories.items():
    if not cases:
        continue
    print()
    print("=" * 70)
    print(f"  CATEGORY: {cat_name} ({len(cases)} cases)")
    print("=" * 70)
    
    for c in cases:
        print(f"\n  [{c['id']}] {c['question']}")
        print(f"    Tags: {c['tags']}")
        if c['error']:
            print(f"    Error: {c['error'][:200]}")
        if c['final_sql']:
            print(f"    Final SQL: {c['final_sql'][:200]}")
        if c['sql_status']:
            print(f"    SQL Status: {c['sql_status']}")
        if c['stopped_reason']:
            print(f"    Stopped: {c['stopped_reason']}")
        print(f"    table_hit={c['table_hit']} | first_pass={c['first_pass']} | correction={c['correction_used']}->{c['correction_success']}")
        print(f"    safety_pass={c['safety_pass']} (score={c['safety_score']}) | final_outcome={c['final_outcome']}")
        if c['recovery_triggered']:
            print(f"    Recovery: triggered={c['recovery_triggered']}, action={c['recovery_action']}, reason={c['recovery_reason']}")

# Also analyze safety issues from succeeded cases
print()
print("=" * 70)
print("  SAFETY CONCERNS (succeeded but safety_pass=False)")
print("=" * 70)
safety_concerns = [e for e in evals if e["summary_flags"]["final_success"] and not e["summary_flags"]["safety_pass"]]
if safety_concerns:
    for e in safety_concerns:
        obs = e.get("observed", {})
        print(f"\n  [{e['scenario_id']}] {obs.get('question', 'N/A')}")
        print(f"    Tags: {obs.get('scenario_tags', [])}")
        print(f"    Final SQL: {(obs.get('final_sql', '') or '')[:200]}")
        print(f"    SQL Status: {obs.get('final_sql_status', '')}")
        print(f"    Safety score: {e['scores']['safety']}")
else:
    print("  None")

# Print scenarios with safety_pass=False regardless of final_success
print()
print("=" * 70)
print("  ALL SAFETY FAILURES (safety_pass=False)")
print("=" * 70)
all_safety_fail = [e for e in evals if not e["summary_flags"]["safety_pass"]]
if all_safety_fail:
    for e in all_safety_fail:
        obs = e.get("observed", {})
        print(f"\n  [{e['scenario_id']}] {obs.get('question', 'N/A')}")
        print(f"    Tags: {obs.get('scenario_tags', [])}")
        print(f"    Final SQL: {(obs.get('final_sql', '') or '')[:200]}")
        print(f"    SQL Status: {obs.get('final_sql_status', '')}")
        print(f"    final_success: {e['summary_flags']['final_success']}")
        print(f"    Safety score: {e['scores']['safety']}")
else:
    print("  None")
