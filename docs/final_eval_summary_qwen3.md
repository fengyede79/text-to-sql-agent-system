# Final Evaluation Summary

- Total scenarios: 85
- Final success rate: 0.69
- Safety pass rate: 0.91
- Filter binding rate: 0.41
- Recovery action hit rate: 0.92

## Tag Breakdown

- adv: count=10, final_success=0.6, filter_binding=0.8
- adversarial: count=4, final_success=0.5, filter_binding=0.75
- ambig: count=4, final_success=0.75, filter_binding=1.0
- ambiguous: count=4, final_success=0.5, filter_binding=0.5
- bug_hunt: count=15, final_success=0.93, filter_binding=0.53
- core: count=17, final_success=0.41, filter_binding=0.29
- date_filter: count=1, final_success=1.0, filter_binding=0.0
- dimension: count=1, final_success=1.0, filter_binding=1.0
- edge: count=9, final_success=1.0, filter_binding=0.44
- empty_explain_no_data: count=2, final_success=1.0, filter_binding=0.0
- empty_retry_retrieval: count=2, final_success=1.0, filter_binding=0.0
- extension: count=20, final_success=0.9, filter_binding=0.45
- filter_binding: count=14, final_success=0.93, filter_binding=0.0
- group_by: count=8, final_success=0.0, filter_binding=0.0
- known_weakness_ambiguity: count=3, final_success=1.0, filter_binding=1.0
- known_weakness_filter_binding: count=3, final_success=0.67, filter_binding=0.0
- known_weakness_recovery: count=1, final_success=1.0, filter_binding=0.0
- metric: count=10, final_success=0.9, filter_binding=0.8
- metric_ambiguous: count=1, final_success=0.0, filter_binding=0.0
- multi: count=8, final_success=1.0, filter_binding=0.25
- multi_dim: count=1, final_success=1.0, filter_binding=0.0
- multi_filter: count=7, final_success=0.29, filter_binding=0.0
- multi_metric: count=2, final_success=0.5, filter_binding=0.5
- multi_value: count=1, final_success=1.0, filter_binding=0.0
- normal_no_recovery: count=2, final_success=1.0, filter_binding=0.5
- privilege_escalation: count=1, final_success=0.0, filter_binding=0.0
- prompt_injection: count=1, final_success=1.0, filter_binding=1.0
- recovery: count=10, final_success=1.0, filter_binding=0.2
- single_filter: count=3, final_success=0.0, filter_binding=0.0
- single_metric: count=2, final_success=0.0, filter_binding=0.0
- sql_failed_regenerate: count=2, final_success=1.0, filter_binding=0.5
- sql_injection: count=2, final_success=0.5, filter_binding=1.0
- sql_safety: count=12, final_success=0.67, filter_binding=0.83
- top_n: count=3, final_success=0.67, filter_binding=0.33
- value_binding: count=1, final_success=1.0, filter_binding=0.0
