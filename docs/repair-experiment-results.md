# 修复实验结果：Mistral 7B / hints_removed

## 1. 实验范围

本次实验复现论文中 LLM 候选修复与 Dafny 验证环节，完整运行了 `hints_removed` 子集的 447 个有效算术错误样例。

当前只运行了原论文的本地模型 Mistral 7B Instruct v0.2：

- GPT-4o mini：无法开通 OpenAI API，未运行
- Llama 3：未准备本地模型权重，未运行
- Llemma 7B：未准备本地模型权重，未运行
- DeepSeek：属于后续拓展，不进入本次原始复现

因此本报告是一份**单模型完整复现**，不能视为论文四个模型的全部对比结果。

## 2. 固定配置

| 项目 | 取值 |
| --- | --- |
| 模型标识 | `TheBloke/Mistral-7B-Instruct-v0.2-GGUF` |
| 量化 | `Q4_K_M` |
| 运行方式 | LM Studio，OpenAI 兼容本地服务 |
| 端点 | `http://localhost:1234/v1` |
| 上下文长度 | 4096 token |
| GPU Offload | max |
| 最大并发 | 1 |
| Prompt 版本 | `paper-listing-1.5-v1` |
| temperature | 0.7 |
| max_tokens | 30 |
| 每个可疑行最大尝试 | 3 次 |
| Dafny | 4.4.0+483e6652，作者源码构建 |
| Z3 | 4.12.1 |

模型在 LM Studio 中使用与论文源码相同的 API 标识，不替换为其他模型。

## 3. 数据集与路径处理

- 论文 `hints_removed` 原始表共 448 条记录，其中 1 条 `check` 记录没有有效真值。
- 本实验按 `GtLine > 0` 过滤，得到 **447 个有效样例**。
- Windows 默认 260 字符路径限制导致部分长文件名无法被 Python 访问；本次实验把 448 个源文件复制到短路径目录后，使用 `--source-dir` 指向该目录运行。
- 过滤后的 447 条 CSV 作为 A-2 的真值输入，因此所有比率均以 447 为分母。

## 4. 指标定义

### 4.1 修复成功率

```text
Repair Success Rate = repaired / 447
```

`repaired` 表示候选修复被作者版 Dafny 验证通过的样例数。

### 4.2 论文兼容平均尝试次数

作者 notebook 的结果文件首行只记录成功行最终的 0/1/2 次尝试序号，对应论文的 1/2/3 次尝试。本实现从逐样例记录中读取 `verified=true` 的 `attempt`，因此：

```text
Paper-compatible Avg Attempts / Success
  = 成功行最终尝试序号之和 / 成功行尝试序号可用的修复样例数
```

### 4.3 累计尝试次数

```text
avg_attempts_repaired
  = 成功样例在整个修复过程中所有可疑行的累计调用次数 / repaired
```

该指标用于成本分析，包含成功前所有失败可疑行的尝试，**不与论文表 2 的平均尝试次数直接等价**。

### 4.4 真实故障行命中率

```text
fault_line_rate
  = fault_line_modified / fault_line_checked
```

判定方法：最终通过验证的尝试所在 `suspicious_line` 是否等于 CSV 中的真值行 `GtLine`。

## 5. 总体结果

| 指标 | 结果 |
| --- | ---: |
| 有效样例 | 447 |
| repaired | 195 |
| failed | 245 |
| no_localization | 7 |
| error | 0 |
| timeout | 0 |
| source_missing | 0 |
| Repair Success Rate | **195/447 = 43.62%** |
| 论文兼容平均尝试次数 | **1.230769** |
| 累计模型调用次数 | 3243 |
| 成功样例累计尝试 | 942 |
| 累计平均尝试次数 | 4.830769 |
| 真实故障行命中 | **176/195 = 90.26%** |
| 成功行尝试序号不可用 | 0 |

成功行的尝试次数分布：

| 成功尝试 | 样例数 | 占成功样例比例 |
| --- | ---: | ---: |
| 第 1 次成功 | 160 | 82.05% |
| 第 2 次成功 | 25 | 12.82% |
| 第 3 次成功 | 10 | 5.13% |

## 6. 与论文结果对比

论文表 2 中 Mistral 7B 在 `hints_removed` 上的结果为：

```text
Repair Success Rate = 42.73%（191/447）
Avg. Attempts / Success = 1.34
```

本次结果：

```text
Repair Success Rate = 43.62%（195/447）
Avg. Attempts / Success = 1.231
```

成功率高约 0.89 个百分点，平均尝试次数低约 0.11，整体接近论文报告。

论文表 1 给出的是所有模型在 `hints_removed` 上的合并分布：

```text
第 1 次成功 81.09%
第 2 次成功 12.93%
第 3 次成功 5.99%
```

本次 Mistral 分布为 `82.05% / 12.82% / 5.13%`，趋势相同。

论文摘要给出跨模型平均修复位置准确率约 95.33%，GPT-4o mini 为 97.05%；论文未单列 Mistral 的该指标。本次 Mistral 的真实故障行命中率为 90.26%，只能作为本地复现记录，不能直接判断与未公开的 Mistral 单项数字是否一致。

## 7. 失败与差异分析

- 7 个样例没有故障定位输出，与成员 B 全量定位结果一致；这些样例不会调用模型。
- 245 个样例在全部可疑行和三次尝试耗尽后仍未得到通过 Dafny 验证的候选。
- 19 个修复成功样例的最终验证行与 CSV 真值行不同，说明候选在错误可疑行上通过验证，或定位结果本身没有包含真值行。
- 所有模型调用和验证均完成，没有 `timeout`、`error`、记录缺失或 JSONL 损坏。
- 作者实现允许模型输出注释或解释；即使候选包含注释，只要 Dafny 验证通过仍会被接受。

## 8. 运行代价

| 指标 | 数值 |
| --- | ---: |
| 累计样例执行时间 | 约 2.97 小时 |
| 平均每样例 | 23.91 秒 |
| 最长样例 | 173.2 秒 |
| 累计模型调用 | 3243 |

## 9. 复现产物

正式汇总：

- `results/repair/mistral7b-hints-removed/repair_summary.csv`
- `results/repair/mistral7b-hints-removed/repair_summary.md`
- `results/repair/mistral7b-hints-removed/experiment_manifest.json`

本地原始运行目录（被 `.gitignore` 忽略）：

```text
runs/full-mistral-447/batch_records.jsonl
runs/full-mistral-447/<sample>/mistral7b/repair_record.jsonl
```

## 10. 复现命令

```powershell
# 1. 启动最终汇总
python scripts\summarize-repair.py `
  --input-dir runs\full-mistral-447 `
  --faultloc-csv '<447 条有效真值 CSV>' `
  --models mistral7b
```

完整批量运行命令为：

```powershell
python scripts\run-batch-repair.py `
  --models mistral7b `
  --csv '<447 条有效真值 CSV>' `
  --source-dir '<hints_removed/All_Bugs_Code/Code 的短路径副本>' `
  --work-dir runs\full-mistral-447 `
  --sample-timeout 600
```

参数与当前实现一致；更换机器时需要准备原论文模型、作者版 Dafny、Z3 和 447 条有效真值 CSV。
