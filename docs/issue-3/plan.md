# Plan: Issue #3

- 新增 `src/dafny_repair/summary.py`：解析账本（按 `(name, model_key)` 取最后一条有效记录）、校验状态、读取 `record_path` 逐样例 JSONL、容错计数并生成按模型汇总。
- 新增 `scripts/summarize-repair.py`：CLI 入口，支持 `--input-dir`、`--models`、`--faultloc-csv`、`--output-dir`/`--output-csv`/`--output-md`。
- 公式：`Repair Success Rate = repaired / total_records`；`平均尝试次数 = 成功修复记录 attempts 之和 / repaired`；`真实故障行命中率 = 命中 GtLine 的 repaired 数 / 可判定 repaired 数`。
- 新增 `tests/test_summary.py` 离线覆盖成功、三次失败、超时、缺失记录、损坏记录、无效样例、确定性、筛选与敏感内容拦截。
- 更新 `docs/llm-repair-module.md` 用法与公式说明。
