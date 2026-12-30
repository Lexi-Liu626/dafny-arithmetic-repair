# Implementation Plan: Issue #1 批量修复实验运行脚本

## Overview

以标准库实现 `dafny_repair.batch` 调度层与 `scripts/run-batch-repair.py` CLI：从 CSV 读取样例、按名称/模型筛选并截断限量，解析源文件与可疑行，按键 `(Name, model_key)` 跳过已完成记录，通过可注入 executor 调用单文件修复入口（默认子进程 + 跨平台超时），将逐样例状态与精简元数据追加到 `<work-dir>/batch_records.jsonl`。

## Architecture Decisions

- **复用现有入口，不改内部行为**：批量执行默认调用 `scripts/run-repair.py` 子进程，沿用其退出码语义（0=repaired，1=failed，2=error），保留 `RepairWorkflow` 三次尝试与 Prompt/参数行为。
- **执行层可注入**：`BatchRunner` 接受 `executor(item) -> ExecutionOutcome`；默认为 `SubprocessExecutor`。离线测试可注入 ScriptedProvider/ScriptedVerifier 驱动的 in-process 执行器，也可直接测试真实子进程超时。
- **续跑账本即结果文件**：`<work-dir>/batch_records.jsonl` 每行一条精简记录，启动时读取并按 `(name, model_key)` 建立已完成集合；`--retry-failed` 仅允许重跑 `failed/error/timeout` 键。
- **可疑行优先级**：`<faultloc-dir>/<Name>.txt` 优先（并兼容 `runs/<Name>/out/<Name>.txt`）；缺失或为空时回退 CSV `LocLines`；皆空记 `no_localization`。
- **状态映射**：`repaired / failed / error / timeout / no_localization / source_missing`，与模块文档 §7 退出码对齐；源文件缺失先记 `source_missing` 且不中断批次。
- **记录白名单字段**：`name/model_key/status/exit_code/duration/suspicious_lines/record_path/attempts/stop_reason/stdout_tail/stderr_tail`；输出尾部截断 ≤2000 字符，不写 Key/Prompt/原始响应。
- **安全路径处理**：CSV 样例名视为外部数据；路径组件消毒，含路径分隔符的非法名称不逃逸源目录/故障定位目录。
- **无限量/无并发**：按 CSV 顺序串行执行；`--limit` 限制筛选后的样例数；`--sample-timeout` 超时终止进程树并继续下一个任务。

## Task List

### Phase 1: 需求与文档
- [x] Task 1: 产出 `docs/issue-1/{spec,plan,task}.md`
  - Acceptance: 覆盖 Objective/Commands/Structure/Style/Testing/Boundaries/Success Criteria
  - Verify: 文档落盘并在 Issue 评论告知
  - Files: `docs/issue-1/*.md`

### Phase 2: 离线契约测试（红）
- [x] Task 2: 编写 `tests/test_batch.py` 覆盖全部验收场景与边界
  - Acceptance: 覆盖 repaired、failed（三次失败）、no_localization（provider 0 调用）、error（模型异常）、筛选/限量、续跑跳过、timeout 继续、字段齐全且无敏感内容、source_missing、输入缺失非 0、--help 0、--dry-run 不执行
  - Verify: 此时测试因缺少 `dafny_repair.batch` 变红
  - Files: `tests/test_batch.py`

### Phase 3: 实现（绿）
- [x] Task 3: 实现 `src/dafny_repair/batch.py` 与 `scripts/run-batch-repair.py`
  - Acceptance: 全部新增测试转绿；不修改 `cli.py`/`workflow.py`
  - Verify: `PYTHONPATH=src python -m unittest discover -s tests -v` 输出 `Ran N tests ... OK`
  - Files: `src/dafny_repair/batch.py`, `scripts/run-batch-repair.py`

### Phase 4: 文档与自审查
- [x] Task 4: 更新 `docs/llm-repair-module.md` 批量运行章节
  - Acceptance: 文件结构、运行命令、选项、状态、续跑与记录字段说明齐全
  - Verify: 文档与 CLI `--help`/记录字段一致
  - Files: `docs/llm-repair-module.md`
- [ ] Task 5: 5 轴自审查 + 开源前置增量检查 + 同段竞争扫描
  - Acceptance: 敏感扫描 0 命中；仅白名单文件入 commit；无在途同段竞争
  - Verify: 扫描脚本 rc=0；`git diff --name-only origin/main...HEAD` 符合范围

## Risks and Mitigations

| Risk | Impact | Mitigation |
|------|--------|------------|
| 样例名含空格/加号导致参数或路径异常 | Med | 子进程参数列表传递（不使用 shell），工作目录组件消毒；测试覆盖 |
| 子进程超时残留 Dafny/子进程 | Med | Popen + 独立进程组/会话，超时杀进程树；记录 `timeout` 并继续 |
| 超时/异常导致记录缺失或半行 | Med | 每样例完成即追加并 flush/换行；读取账本忽略损坏行 |
| 批量记录误含 Prompt/原始响应/密钥 | High | 记录字段白名单；仅保留 stdout/stderr 尾部；测试断言禁止字段与哨兵值不出现 |
| 续跑重复处理 | Med | 启动读取账本，按 `(name, model_key)` 跳过；`--retry-failed` 精确范围 |

## Open Questions

- 无。