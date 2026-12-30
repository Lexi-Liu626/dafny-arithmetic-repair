# Spec: Issue #1 — A-1 实现批量修复实验运行脚本

> 来源：Issue #1 正文与 Issue Agent 发布的 Spec 评论；基线 `main`。

## Objective

新增批量修复实验运行脚本：读取 `results/dataset/faultloc_repro.csv` 与逐样例可疑行文件，批量调用现有单文件修复入口 `scripts/run-repair.py`（`src/dafny_repair/workflow.py:103` `RepairWorkflow`），输出逐样例 JSONL 实验记录 `<work-dir>/batch_records.jsonl`，供成员 A 在本地人工执行真实模型实验。

## Scope

In：

- 新增 `src/dafny_repair/batch.py`：CSV 读取、名称/模型筛选、可疑行解析、有限量/续跑账本、状态映射、可注入 executor 与子进程超时执行层。
- 新增 `scripts/run-batch-repair.py`：批量 CLI 入口。
- 新增 `tests/test_batch.py`：全离线单元测试（Scripted/Fake Provider + 可注入 executor）。
- 修改 `docs/llm-repair-module.md`：新增批量运行章节。
- 新增 `docs/issue-1/spec.md`、`plan.md`、`task.md`：本次实现的需求/方案/任务留档。

Out：

- 不实现 DeepSeek。
- 不改 `cli.py` / `workflow.py` 既有行为。
- 不改论文 Prompt、`configs/paper_models.json`、模型标识、`temperature=0.7`、`max_tokens=30`。
- 不改故障定位算法。
- 不提交 API Key、真实密钥或大体积模型输出。
- 不引入第三方 Python 依赖；不做并发。

## Commands

```bash
# 离线单元测试（全量）
PYTHONPATH=src python -m unittest discover -s tests -v

# 批量 CLI 帮助与计划预览
python scripts/run-batch-repair.py --help
python scripts/run-batch-repair.py --dry-run \
  --source-dir <dataset>/All_Bugs_Code/Code \
  --faultloc-dir <runs-root> --work-dir runs/batch-repair

# 真实模型批量运行（人工本地执行）
python scripts/run-batch-repair.py \
  --csv results/dataset/faultloc_repro.csv \
  --source-dir <dataset>/All_Bugs_Code/Code \
  --faultloc-dir <runs-root> \
  --models gpt-4o-mini \
  --work-dir runs/batch-repair \
  --sample-timeout 1800
```

## Project Structure

```text
src/dafny_repair/batch.py      # 批量调度、筛选、续跑账本、状态映射、执行层
scripts/run-batch-repair.py    # 批量 CLI 转发入口
tests/test_batch.py            # 离线单元测试
docs/llm-repair-module.md      # 模块文档（新增批量运行章节）
docs/issue-1/                  # 本 Issue 需求/方案/任务留档
```

## Code Style

- Python 3.12，标准库优先，模块/函数/类/字段均有清晰命名与类型标注。
- 仅通过 `subprocess` 调用 `scripts/run-repair.py`，以参数列表传递路径（文件名可含空格）。
- 状态常量集中定义；记录字段显式白名单，不把 Prompt/原始响应/环境变量写入批量记录。

## Testing Strategy

- 框架：`unittest`（`tests/test_batch.py`），零网络、零第三方依赖。
- 覆盖：repaired、三次失败 failed、no_localization（provider 0 调用）、模型异常 error、名称/模型筛选与限量、续跑跳过已完成键、timeout 且批次继续、记录字段齐全且无密钥/Prompt/原始响应、源文件缺失 source_missing 不中断、CSV/`--source-dir` 缺失非 0 退出、`--help` 退出 0、`--dry-run` 只打印计划。
- 执行层可注入：测试用 ScriptedProvider/ScriptedVerifier 驱动的 in-process executor 与真实 `SubprocessExecutor` 超时用例并行验证。

## Boundaries

- Always：编码前先写文档与失败测试；提交前执行开源前置增量检查；只 add 需求相关文件；不修改现有模块行为。
- Ask first：扩大范围到并发、真实模型调用、新增依赖或修改 Prompt/模型配置。
- Never：提交 `.env`/密钥；提交大体积模型输出或运行目录；改动 `configs/paper_models.json` 与 Prompt 模板；引入第三方依赖。

## Success Criteria

- `PYTHONPATH=src python -m unittest discover -s tests -v` 全通过（现有 + 新增）。
- 所有验收场景在 `tests/test_batch.py` 中有对应断言。
- CSV 或 `--source-dir` 缺失时非 0 退出并在 stderr 说明；源文件缺失记 `source_missing` 且继续批次。
- `python scripts/run-batch-repair.py --help` 退出码 0；`--dry-run` 不调用模型。
- 仅标准库；Prompt 与 `configs/paper_models.json` 未改；无密钥、`.env` 未提交。

## Open Questions

- 无。