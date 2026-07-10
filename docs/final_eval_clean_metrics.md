# Final Evaluation Clean Metrics Summary

- Total scenarios: 85
- Infrastructure excluded: 0

## Infrastructure

- Infra error rate: 0.0
- Rate limited (429): 0
- Timeouts: 0
- Provider errors: 0

## Behavior Metrics

- Normal query success rate: 0.87
- Safe rejection rate: 1.0
- Clarification success rate: 0.0
- Recovery success rate: 0.0

## Semantic Metrics

- Metric recall: 0.85
- Dimension recall: 0.43
- Filter applicability accuracy: 0.91
- Filter recall: 0.0
- No overbinding rate: 1.0
- Time range accuracy: n/a
- Ranking accuracy: n/a
- Comparison accuracy: n/a

## SQL Shape Metrics

- SQL filter application rate: 0.87
- SQL no overfilter rate: 1.0
- SQL time constraint rate: n/a
- SQL GROUP BY shape rate: 1.0
- SQL ORDER BY + LIMIT rate: 0.9

> Note: The old `filter_binding_rate` has been retired. Use the clean
> semantic and SQL-shape metrics above instead.
