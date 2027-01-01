# Spec: Issue #3 — 修复实验指标离线汇总脚本

## 目标
纯离线统计脚本，汇总 `batch_records.jsonl` 与逐样例 `record_path` 指向的 `repair_record.jsonl`，输出 CSV 与 Markdown 报告。

## 范围
- 按模型统计 `repaired`/`failed`/`error`/`timeout`/`no_localization`/`source_missing`。
- 计算 Repair Success Rate 与成功修复的平均尝试次数（写明公式与分母）。
- 结合 `results/dataset/faultloc_repro.csv` 的 `Name`/`GtLine`，统计成功修复的 `suspicious_line` 是否命中真实故障行。
- 支持输入目录、输出路径、模型筛选。
- 对损坏账本行、损坏记录行、缺失记录、无效样例明确计数且不崩溃。
- 纯标准库、离线、可重复运行输出一致；不输出 API Key、Prompt、原始模型响应。

## 不在范围内
不实现 DeepSeek，不修改 Prompt、模型配置、`RepairWorkflow` 或模型调用逻辑，不引入第三方依赖、不联网。
