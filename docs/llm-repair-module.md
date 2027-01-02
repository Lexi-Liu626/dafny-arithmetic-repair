# 成员 A：LLM 修复模块实现说明

> 对应论文 4.2、5.2 节与作者实现 `APR/Model/`。
> 当前范围：原论文 GPT-4o mini、Llama 3、Mistral 7B、Llemma 7B 的复现。
> DeepSeek 属于后续拓展，不在本模块中实现。

## 1. 模块职责

成员 A 的模块读取成员 B 的故障定位结果，然后执行：

```text
原始 Dafny 文件 + 可疑行号
  -> 在目标行添加 //buggy line
  -> 构造论文 Listing 1.5 Prompt
  -> 调用原论文模型
  -> 按作者正则提取候选修复
  -> 替换目标行并写入 check.dfy
  -> 调用作者改造版 Dafny 验证候选
  -> 成功则返回；失败则最多重试 3 次
```

作者源码中的一个重要行为被原样保留：对同一可疑行重试时，不传入上一轮候选、验证日志或错误信息，三次请求内容相同。

## 2. 文件结构

| 文件 | 作用 |
| --- | --- |
| `configs/paper_models.json` | 四个原论文模型及参数 |
| `prompts/paper_prompt_v1.json` | 论文 Listing 1.5 的 system/user Prompt 模板 |
| `src/dafny_repair/prompt.py` | `//buggy line` 标记、Prompt 拼接、候选行替换 |
| `src/dafny_repair/response.py` | 复现作者 `ExtractExpression` 正则 |
| `src/dafny_repair/provider.py` | OpenAI 兼容的 Chat Completions 调用 |
| `src/dafny_repair/verifier.py` | 调用作者构建的 `Dafny.exe` 验证候选 |
| `src/dafny_repair/workflow.py` | 三次尝试、候选验证、JSONL 记录 |
| `src/dafny_repair/cli.py` | 命令行入口 |
| `src/dafny_repair/batch.py` | 批量调度、筛选、续跑账本、状态映射与超时执行层 |
| `src/dafny_repair/summary.py` | 离线汇总账本与逐样例记录，生成 CSV/Markdown 报告 |
| `scripts/run-batch-repair.py` | 批量修复实验 CLI 入口 |
| `scripts/summarize-repair.py` | 修复实验指标离线汇总 CLI 入口 |
| `tests/` | 完全离线的单元测试（含 `tests/test_batch.py`、`tests/test_summary.py`） |

## 3. 忠实复现的行为

### 3.1 原论文模型

模块只注册以下四个模型：

| CLI 名称 | 模型标识 | 接入方式 |
| --- | --- | --- |
| `gpt-4o-mini` | `gpt-4o-mini-2024-07-18` | OpenAI API，读取 `OPENAI_API_KEY` |
| `llama3` | `LM Studio Community/Meta-Llama-3-8B-Instruct-GGUF` | LM Studio |
| `mistral7b` | `TheBloke/Mistral-7B-Instruct-v0.2-GGUF` | LM Studio |
| `llemma7b` | `TheBloke/llemma_7b-GGUF` | LM Studio |

本地模型默认端点为 `http://localhost:1234/v1`，固定 API Key 参数为 `lm-studio`，与作者源码一致。

### 3.2 Prompt 与参数

- System Prompt 与论文 Listing 1.5 和 `APIModels.cs:52` 一致。
- User Prompt 是完整 Dafny 源码加 `\nfixed line: \n`。
- 目标行末尾追加 ` //buggy line`。
- `temperature = 0.7`
- `max_tokens = 30`
- 不传入 Dafny 的实际错误信息。

作者 `MarkBuggyLine` 在目标行追加注释时自带 `\n`，随后又用系统换行符拼接全部行，因此会产生额外换行。模块保留这一实现细节，保证 Prompt 与作者基线一致。

### 3.3 响应解析

使用作者相同正则：

```regex
'''(.*?)'''|```(.*?)```|`(.*?)`|"(.*?)"
```

为保持复现一致，模块不会自动修复作者提取逻辑的已知问题。例如：

````text
```dafny
return -x;
```
````

会被提取为包含 `dafny` 语言标签的多行文本，可能造成候选验证失败。该行为在测试中被明确锁定。

### 3.4 重试与停止条件

- 每个可疑行最多请求模型 3 次。
- 只有“候选写入 `check.dfy` 后验证失败”才进入下一次尝试。
- 模型 API、响应结构、文件读写或验证器启动异常会立即终止，与作者 `Candidate()` 重新抛出异常的行为一致。
- 一旦候选通过 Dafny 验证，整个修复流程立即返回，不再处理后续可疑行。
- 同一可疑行连续失败 3 次后，才处理下一个可疑行。

## 4. 运行前准备

### 4.1 Dafny 验证环境

模块使用成员 B 已经验证过的作者构建版：

```text
upstream\APRepair-of-Arithmetic-Programs-in-Dafny-using-LLMs-main\dafny\Binaries\net6.0\Dafny.exe
```

只要该文件存在，模块会自动发现。也可以通过 `APR_WORKDIR` 或 `--dafny-exe` 指定。

### 4.2 GPT-4o mini

将 `.env.example` 复制为 `.env`，填入：

```dotenv
OPENAI_API_KEY=...
```

`.env` 已被 `.gitignore` 忽略。模块不会把 Key 写入 Prompt、命令行摘要或 JSONL 记录。

### 4.3 本地模型

在 LM Studio 中加载对应模型并启动 OpenAI Compatible Server。默认端点为：

```text
http://localhost:1234/v1
```

可通过 `--endpoint` 覆盖。

### 4.4 候选验证隔离补丁

`patches/0001-apr-local-adapter.patch` 让 `APR_REPAIR_OFF=1` 跳过修复，但验证失败时仍会运行故障定位。

`patches/0002-apr-validation-isolation.patch` 增加 `APR_FAULT_LOC_OFF=1`，使候选验证时只运行 Dafny 验证，不重复故障定位，也不会改写正在验证的 `check.dfy`。该补丁不修改算法，只增加本地调用开关。

应用顺序：

```powershell
$author = 'D:\Dafny\dafny-arithmetic-repair\upstream\APRepair-of-Arithmetic-Programs-in-Dafny-using-LLMs-main'
git -C $author apply 'D:\Dafny\dafny-arithmetic-repair\patches\0001-apr-local-adapter.patch'
git -C $author apply 'D:\Dafny\dafny-arithmetic-repair\patches\0002-apr-validation-isolation.patch'
```

应用后需要重新构建 `Dafny.exe`。即使暂未应用 0002，成员 A 模块仍能按退出码判断验证结果，只是失败尝试会额外触发一次故障定位。

## 5. 使用方式

### 5.1 使用成员 B 的定位文件

如果成员 B 的定位输出在：

```text
results\faultloc\listing-1.2-abs-bug.txt
```

运行：

```powershell
python scripts\run-repair.py `
  --source examples\listing-1.2-abs-bug.dfy `
  --model gpt-4o-mini
```

不传 `--lines` 时，默认读取 `results\faultloc\<源文件名>.txt`。

### 5.2 直接指定行号

```powershell
python scripts\run-repair.py `
  --source examples\listing-1.2-abs-bug.dfy `
  --lines "10" `
  --model gpt-4o-mini
```

多个可疑行可用分号分隔，例如 `--lines "10;12"`。

### 5.3 使用本地模型

```powershell
python scripts\run-repair.py `
  --source examples\listing-1.2-abs-bug.dfy `
  --lines "10" `
  --model mistral7b
```

### 5.4 Windows 包装脚本

```bat
scripts\run-repair.cmd --source examples\listing-1.2-abs-bug.dfy --lines "10" --model gpt-4o-mini
```

### 5.5 批量修复实验

批量脚本读取 `results/dataset/faultloc_repro.csv`，为每个样例解析源文件与可疑行，并通过子进程调用 `scripts/run-repair.py`（不修改 `cli.py` / `RepairWorkflow` 行为），把逐样例状态追加到 `<work-dir>/batch_records.jsonl`。

```bash
# 只查看计划，不调用模型，也不写账本
python3 scripts/run-batch-repair.py --dry-run \
  --source-dir <数据集>/All_Bugs_Code/Code \
  --faultloc-dir results/faultloc \
  --work-dir runs/batch-repair

# 按样例名/模型筛选并限量运行（真实模型调用由人工在本地执行）
python3 scripts/run-batch-repair.py \
  --source-dir <数据集>/All_Bugs_Code/Code \
  --faultloc-dir runs \
  --models gpt-4o-mini \
  --names abs-bug,many-branches \
  --limit 2 \
  --work-dir runs/batch-repair \
  --sample-timeout 1800

# 中断后继续：默认跳过账本中已存在的 (Name, model_key) 键
python3 scripts/run-batch-repair.py \
  --source-dir <数据集>/All_Bugs_Code/Code \
  --work-dir runs/batch-repair

# 仅重跑上次 status 为 failed/error/timeout 的键
python3 scripts/run-batch-repair.py \
  --source-dir <数据集>/All_Bugs_Code/Code \
  --work-dir runs/batch-repair --retry-failed
```

常用选项：

| 选项 | 说明 |
| --- | --- |
| `--csv` | 故障定位 CSV，默认 `results/dataset/faultloc_repro.csv` |
| `--source-dir` | `<Name>.dfy` 源文件目录；缺失时非 0 退出并在 stderr 说明 |
| `--faultloc-dir` | `<Name>.txt` 可疑行目录（优先读取；也兼容 `runs/<Name>/out/<Name>.txt`）；缺失或为空回退 CSV `LocLines`，皆空记 `no_localization` |
| `--models` | 原论文模型键，逗号分隔或重复传入，默认 `gpt-4o-mini` |
| `--names` | 样例名筛选，逗号分隔或重复传入 |
| `--limit` | 筛选后限制样例数量（按 CSV 顺序，0 表示不限制） |
| `--work-dir` | 批量工作目录，账本为 `<work-dir>/batch_records.jsonl` |
| `--sample-timeout` | 单样例超时秒数，默认 1800，0 表示不限制；超时终止子进程并继续批次 |
| `--retry-failed` | 仅重跑账本中状态为 `failed` / `error` / `timeout` 的键 |
| `--dry-run` | 只打印计划，不调用模型、不写账本 |

批量记录字段固定为：
`name`、`model_key`、`status`、`exit_code`、`duration`、`suspicious_lines`、`record_path`、`attempts`、`stop_reason`、`stdout_tail`、`stderr_tail`。
其中 `stdout_tail` / `stderr_tail` 各截断至最多 2000 字符，记录不包含 API Key、Prompt 或模型原始响应。

状态与单样例退出码的对应关系：

| 状态 | 含义 |
| --- | --- |
| `repaired` | 找到通过验证的候选（`run-repair` 退出码 0） |
| `failed` | 三次尝试均未通过验证（退出码 1） |
| `error` | 参数、环境、模型调用或验证器启动异常（退出码 2 及其他异常退出） |
| `timeout` | 单样例超过 `--sample-timeout`，子进程被终止，批次继续 |
| `no_localization` | 可疑行文件与 CSV `LocLines` 均为空，不调用模型 |
| `source_missing` | `--source-dir/<Name>.dfy` 不存在，记录后继续批次 |

### 5.6 修复实验指标汇总（离线）

汇总脚本只读取 `<input-dir>/batch_records.jsonl` 与各记录 `record_path` 指向的 `repair_record.jsonl`，结合 `results/dataset/faultloc_repro.csv` 输出 `repair_summary.csv` 与 `repair_summary.md`。纯标准库、离线执行，不输出 API Key、Prompt 或原始模型响应。

```bash
python3 scripts/summarize-repair.py \
  --input-dir runs/batch-repair \
  --faultloc-csv results/dataset/faultloc_repro.csv \
  --models gpt-4o-mini \
  --output-dir runs/batch-repair/summary
```

常用选项：

| 选项 | 说明 |
| --- | --- |
| `--input-dir` | 批量工作目录，默认 `runs/batch-repair`；账本默认为 `<input-dir>/batch_records.jsonl` |
| `--ledger` | 显式指定账本 JSONL 路径（可选） |
| `--faultloc-csv` | 故障定位 CSV（含 `Name`/`GtLine`），默认 `results/dataset/faultloc_repro.csv` |
| `--models` | 模型筛选，逗号分隔或重复传入（不传则汇总全部模型） |
| `--output-dir` | 输出目录，默认同 `--input-dir`，写入 `repair_summary.csv` 与 `repair_summary.md` |
| `--output-csv` / `--output-md` | 显式指定 CSV / Markdown 输出路径 |

统计口径与公式（报告内同步写明）：

- 账本按 `(Name, model_key)` 去重，保留最后一条有效记录；状态计数之和等于 `total_records`。
- `Repair Success Rate = repaired / total_records`，分母为该模型全部有效账本记录数。
- `累计尝试次数 repaired_attempts_sum` 与 `avg_attempts_repaired`：汇总成功样例在整个修复过程中累计的所有模型调用，分母为 `repaired`。该值可用于成本/调用量分析，但不能直接与论文表 2 的 `Avg. Attempts / Success` 比较。
- `论文兼容平均尝试次数 avg_successful_line_attempts = 成功行最终尝试序号之和 / successful_line_attempts_checked`。作者结果文件首行只记录成功行的 0/1/2 次尝试序号（对应 1/2/3 次），本实现读取逐样例记录中 `verified=true` 的 `attempt`。同时输出 `successful_line_attempt_1/2/3` 分布；缺失或无法解析成功行尝试序号的样例计入 `successful_line_attempt_unavailable`。
- `真实故障行命中率 = fault_line_modified / fault_line_checked`，判定使用成功记录中 `verified` 尝试的 `suspicious_line` 与 CSV `GtLine` 比对；缺少有效 `GtLine` 或成功记录缺失时计入 `fault_line_unavailable`。
- 异常计数：`missing_records`（应存在的逐样例记录文件缺失）、`corrupt_record_lines`（逐样例 JSONL 损坏行）、`invalid_samples`（账本记录字段/状态无效）、`corrupt_ledger_lines`（账本损坏 JSONL 行）、`invalid_gt_rows`（CSV 无效真值行）。

## 6. 输出与实验记录

每次尝试都会追加一条 JSONL 记录，默认位于：

```text
runs\repair\<源文件名>\repair_record.jsonl
```

`runs/` 已被 `.gitignore` 忽略。每条记录包含：

- 时间戳
- 模型名称与精确模型标识
- Prompt 版本
- `temperature`、`max_tokens`
- 可疑行号
- 1-based `attempt` 与作者结果文件对应的 0-based `author_attempt_index`
- system/user Prompt
- 模型原始响应
- 提取出的候选
- `check.dfy` 路径
- 验证结果、返回码、是否超时、耗时、stdout/stderr
- 处理状态和异常信息

记录中不包含 API Key。

批量运行的账本位于 `<work-dir>/batch_records.jsonl`，每个样例（按 `Name` 与 `model_key`）
追加一条精简记录；它只保存状态与调用元数据，详细尝试记录仍保留在各样例的
`record_path` 指向的 `repair_record.jsonl` 中。

## 7. 退出码

| 退出码 | 含义 |
| --- | --- |
| `0` | 找到通过 Dafny 验证的候选 |
| `1` | 所有可疑行和尝试均未得到有效候选 |
| `2` | 参数、环境、模型调用、记录或验证器启动错误 |

## 8. 离线测试

运行全部成员 A 测试：

```bat
scripts\test-member-a.cmd
```

或：

```powershell
$env:PYTHONPATH = 'src'
python -m unittest discover -s tests -v
```

测试不访问网络，也不需要真实 API Key 或模型权重。通过替换 Provider 和 Verifier 覆盖：

- Prompt 与模型配置
- HTTP 请求结构和响应解析
- 正则边界情况
- 三次无反馈重试
- 首个成功后停止
- 三次失败后切换到下一可疑行
- 模型异常立即终止
- Dafny 命令、环境变量、返回码和超时
- 批量运行的成功、三次失败、无定位结果、模型异常、筛选与限量、续跑跳过、超时继续、
  源文件缺失、记录字段白名单与敏感内容拦截（`tests/test_batch.py`，使用 Mock Provider 与可注入 executor）

## 9. 当前边界

成员 A 模块、A-1 批量运行、A-2 汇总和 A-3 离线端到端回归测试均已完成，当前共 65 项离线测试通过。

真实运行已完成：

- Mistral 7B Instruct v0.2 `Q4_K_M` 单样例 smoke test
- Mistral 7B 在 `hints_removed` 447 个有效样例上的全量修复实验
- 修复成功率 195/447 = 43.62%，论文兼容平均尝试次数 1.231

见 [`docs/repair-experiment-results.md`](repair-experiment-results.md) 和 `results/repair/mistral7b-hints-removed/`。

尚未运行：

- GPT-4o mini：无法开通 OpenAI API
- Llama 3、Llemma 7B：尚未准备本地模型权重
- `ground_truth` 的 2,657 个变异样例
- DeepSeek：属于后续拓展，不进入本次原始复现
