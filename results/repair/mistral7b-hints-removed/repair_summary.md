# Repair Experiment Summary — Mistral 7B / hints_removed

- Model key: `mistral7b`
- Model identifier: `TheBloke/Mistral-7B-Instruct-v0.2-GGUF`
- Quantization: `Q4_K_M`
- Raw ledger: `runs/full-mistral-447/batch_records.jsonl` (gitignored)
- Fault localization input: `results/dataset/faultloc_repro.csv`, filtered to `GtLine > 0`

## Formulas and denominators（公式与分母）

- Repair Success Rate = repaired / total_records; denominator = 447 valid deduplicated ledger records.
- Cumulative Attempts (successful repairs) = sum(all attempts recorded for repaired samples) / repaired; denominator = 195. This counts attempts across every suspicious line and is not the paper table's attempt metric.
- Paper-compatible Avg Attempts / Success = sum(verified attempt index of successful line, 1..3) / successful_line_attempts_checked; denominator = 195 repaired samples with a parseable verified attempt. The author result file stores this successful-line index as 0/1/2, corresponding to 1/2/3 attempts.
- Real Fault Line Rate = fault_line_modified / fault_line_checked; denominator = 195 repaired records with a valid verified line and CSV `GtLine`.
- Status counts sum to total_records; ledger records are deduplicated by `(Name, model_key)`, keeping the last valid record.
- Anomalies: `missing_records`, `corrupt_record_lines`, `invalid_samples`, `corrupt_ledger_lines`, and `invalid_gt_rows` are counted separately.

## Per-model metrics

| model_key | total | repaired | failed | error | timeout | no_localization | source_missing | success_rate | cumulative_attempts_sum | avg_cumulative_attempts | successful_line_attempts_sum | successful_line_attempts_checked | avg_successful_line_attempts | attempt_1_successes | attempt_2_successes | attempt_3_successes | successful_attempt_unavailable | fault_line_checked | fault_line_modified | fault_line_mismatch | fault_line_unavailable | fault_line_rate | missing_records | corrupt_record_lines | invalid_samples |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| mistral7b | 447 | 195 | 245 | 0 | 0 | 7 | 0 | 0.436242 | 942 | 4.830769 | 240 | 195 | 1.230769 | 160 | 25 | 10 | 0 | 195 | 176 | 19 | 0 | 0.902564 | 0 | 0 | 0 |

## Anomaly totals

- corrupt_ledger_lines: 0
- invalid_ledger_records (model unassigned): 0
- invalid_samples: 0
- missing_records: 0
- corrupt_record_lines: 0
- invalid_gt_rows: 0

## Output boundary

- The report includes aggregate counts only; it does not output API keys, prompts, or raw model responses.
