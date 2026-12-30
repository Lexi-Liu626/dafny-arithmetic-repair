# Task List: Issue #1 批量修复实验运行脚本

## Task 1: 需求/方案/任务文档

- [x] 写入 `docs/issue-1/spec.md`、`plan.md`、`task.md`
- Acceptance: 文档覆盖需求、命令、结构、测试策略、边界与成功标准
- Verify: 文件存在且与 Issue Spec 一致
- Files: `docs/issue-1/spec.md`, `docs/issue-1/plan.md`, `docs/issue-1/task.md`
- Dependencies: 无

## Task 2: 批量模块离线测试（红）

- [x] 编写 `tests/test_batch.py`
- Acceptance: 覆盖 repaired、三次失败 failed、no_localization（provider 0 调用）、模型异常 error、筛选与限量、续跑跳过、timeout 继续、记录字段白名单与敏感内容、source_missing、CSV/源目录缺失、`--help`、`--dry-run`
- Verify: 运行 `PYTHONPATH=src python -m unittest discover -s tests -v` 时新测试失败（模块尚不存在）
- Files: `tests/test_batch.py`
- Dependencies: Task 1

## Task 3: 实现调度模块与 CLI（绿）

- [x] 新增 `src/dafny_repair/batch.py`
- [x] 新增 `scripts/run-batch-repair.py`
- Acceptance: 全部测试通过；仅标准库；`cli.py`/`workflow.py`/Prompt/模型配置未改
- Verify: `PYTHONPATH=src python -m unittest discover -s tests -v` → `Ran N tests` 且 `OK`
- Files: `src/dafny_repair/batch.py`, `scripts/run-batch-repair.py`
- Dependencies: Task 2

## Task 4: 模块文档批量章节

- [x] 更新 `docs/llm-repair-module.md`
- Acceptance: 文件结构、批量运行命令、选项、状态、续跑、记录字段与测试命令说明
- Verify: 文档命令与 `python scripts/run-batch-repair.py --help` 一致
- Files: `docs/llm-repair-module.md`
- Dependencies: Task 3

## Task 5: 自审查与交付检查

- [ ] 5 轴自审查通过
- [ ] 开源前置增量检查（无关内容拦截 + 敏感扫描）通过
- [ ] Step 5b 在途 PR 全量翻页扫描 / Step 6b 交付物存在性门
- Acceptance: 敏感扫描 0 命中；改动仅包含本 Issue 文件；PR 已创建并通知 QA
- Verify: 扫描脚本 rc=0；`pulls get` 回读 `state=open`
- Files: 交付流程产物（PR/评论）
- Dependencies: Task 4