# Plan: Issue #6 — A-1/A-2 离线端到端集成回归测试

## 方案
- 新增 `tests/test_e2e_integration.py`（unittest，标准库）。
- 夹具类 `E2EFixture`：在 `tempfile.TemporaryDirectory` 下生成 CSV（`Name`/`LocLines`/`GtLine`）、源文件（`<Name>.dfy`）、faultloc txt（`<Name>.txt`）与工作目录。
- 执行层 `ScriptedWorkflowExecutor`：按样例注入 Scripted Provider/Verifier，直接运行真实 `RepairWorkflow`，写出真实 `repair_record.jsonl`，返回 `ExecutionOutcome`（repaired→0、failed→1、timeout→`timed_out=True`）。
- A-1：`BatchRunner(executor=executor).run()` 产出 `batch_records.jsonl`；随后注入异常数据（删除某个 record 文件、追加损坏 JSONL 行、追加无效账本记录）。
- A-2：`summarize_ledger` 生成报告对象并写 CSV/Markdown；`scripts/summarize-repair.py` 子进程复算并逐字节比对。

## 测试 seam
- A-1 对外 seam：`BatchRunner.run()` 输出的 ledger 记录字段集合与 `record_path`。
- A-2 对外 seam：`summarize_ledger()` / `write_csv_report()` / `write_markdown_report()` 与脚本 CLI 输出文件。

## 预期指标（单模型 gpt-4o-mini，8 条有效记录）
`total=8, repaired=4, failed=1, error=0, timeout=1, no_localization=1, source_missing=1`；`repair_success_rate=4/8=0.5`；`repaired_attempts_sum=7`，`avg_attempts_repaired=7/4=1.75`；`fault_line_checked=3, modified=2, mismatch=1, unavailable=1`，`fault_line_rate=2/3`；异常：`missing_records=1, corrupt_record_lines=2, invalid_samples=1, corrupt_ledger_lines=1`。