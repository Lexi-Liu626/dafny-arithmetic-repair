# Spec: Issue #6 — A-3 A-1/A-2 离线端到端集成回归测试

## 目标
新增离线端到端集成测试，贯通「faultloc 输出 → A-1 批量调度 → 逐样例 `repair_record.jsonl` → `batch_records.jsonl` → A-2 汇总 → CSV/Markdown」，全链路使用 Mock Provider / Mock Verifier，完全离线且确定性。

## 范围
- 临时目录构造最小夹具：`faultloc_repro.csv`（`Name`/`LocLines`/`GtLine`）、Dafny 源文件、可疑行 txt、模拟运行目录。
- 通过 `BatchRunner` + 可注入执行层（真实 `RepairWorkflow` + Scripted Provider/Verifier）运行样例，产出真实 ledger 与逐样例记录。
- 覆盖 `repaired`、三次失败、`timeout`、`no_localization`、`source_missing`、缺失记录、损坏 JSONL（记录行与账本行）。
- A-2 通过 `summarize_ledger` 与 `scripts/summarize-repair.py` 生成 CSV/Markdown，断言字段契约、公式、分母与异常计数。
- 使用两套等价输入连续运行时，A-2 汇总输出 `repair_summary.csv` 与 `repair_summary.md` 逐字节一致；临时文件清理，不污染仓库。

## 不在范围内
不实现 DeepSeek；不调用真实模型、LM Studio、Dafny 或网络；不读写 `.env`；不提交 `runs/`、模型输出、Prompt、原始模型响应；不修改 Prompt、模型标识、temperature=0.7、max_tokens=30、`RepairWorkflow` 核心行为；不引入第三方依赖。
