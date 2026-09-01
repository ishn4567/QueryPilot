# Dataset and baseline workflow

`generate_features.py` converts the opt-in state trace into `features.csv`.
The initial feature set is intentionally simple and reproducible: depth,
bound gap, candidate count/support statistics, cache occupancy, terminal
status, and timing. Compact restriction bytes in the trace retain sufficient
information to construct tripartite, factor, variable, restriction, or
dependency graphs in a later representation-comparison experiment.

```bash
python3 research/generate_features.py results/baseline_trace/search_states.jsonl \
  --output results/baseline_trace/features.csv
```

Baseline order: fixed Wang DFS (reproduction), random legal ordering,
support-based ordering, then graph-score ordering. Any policy must retain all
legal candidates and must run the unchanged verifier on its emitted proof.
