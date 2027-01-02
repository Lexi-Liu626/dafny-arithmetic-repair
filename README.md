# Dafny 算术错误自动修复复现项目

本仓库用于课程论文复现，研究如何结合形式化规格、霍尔逻辑（Hoare Logic）和大语言模型（LLM），定位并修复 Dafny 程序中的算术错误。

## 论文信息

- **论文标题：** Specification-Guided Repair of Arithmetic Errors in Dafny Programs using LLMs
- **中文暂译：** 基于规格引导的 Dafny 程序算术错误修复
- **作者：** Valentina Wu、Alexandra Mendes、Alexandre Abreu
- **预印本：** https://arxiv.org/abs/2507.03659
- **正式出版信息：** SEFM 2025，DOI：[10.1007/978-3-032-10444-1_16](https://doi.org/10.1007/978-3-032-10444-1_16)

## 一、项目目标

尝试复现论文提出的自动程序修复（Automated Program Repair，APR）方法。该方法以 Dafny 程序及其形式化规格为基础，通过程序状态推理和故障定位确定可疑语句，再利用大语言模型生成候选修复，最后调用 Dafny 验证器检查修复结果。

本项目重点关注以下环节：

1. **程序与规格分析：** 理解 Dafny 程序、前置条件、后置条件和循环不变式。
2. **故障定位：** 根据霍尔逻辑分析语句执行前后的程序状态，识别可疑语句。
3. **候选修复生成：** 将必要的程序上下文和可疑语句提供给大语言模型，生成修复候选。
4. **形式化验证：** 将候选修复应用到程序中，并使用 Dafny 验证器检查其是否满足规格。
5. **实验评估：** 在论文使用的数据集和实验设置基础上，评估故障定位与修复效果。

> 注意：形式化验证只能说明程序满足给定规格；它依赖规格本身正确且充分。本项目需要区分“通过验证”和“符合真实预期行为”。

## 二、当前进度

- [x] 创建 GitHub 项目仓库
- [x] 建立初始项目文档
- [x] 阅读论文全文并整理方法细节（见 `docs/paper-notes.md`）
- [x] 检查作者是否公开源代码、数据集及实验制品（已定位到作者实现仓库，见第五节）
- [x] 搭建 Dafny 开发与验证环境（Dafny 4.4.0 + Z3 4.12.1，见 `docs/environment-setup.md`）
- [x] 运行作者提供的原始实现或最小示例（3 个最小样例已验证，见 `examples/`）
- [x] 梳理并实现故障定位流程（状态计算机制见 `docs/fault-localization-analysis.md`）
- [x] 梳理并实现大语言模型修复流程（原论文四模型、Prompt、响应提取、三次重试与 Dafny 候选验证核心模块、65 项离线测试和 Mistral 7B 真实 smoke test 已完成，见 `docs/llm-repair-module.md`）
- [x] 集成 Dafny 验证器（批量调用接口与超时处理见 `scripts/`）
- [x] 完成故障定位批量实验（DafnyBench 447 个有效真值样例，见 `docs/fault-loc-results.md`）
- [x] 完成 Mistral 7B `hints_removed` 447 样例全量修复实验（195/447 = 43.62%，见 `docs/repair-experiment-results.md`）

### 环境与验证基线（Stage 0 / Stage 1 已完成）

| 项目 | 结论 |
|---|---|
| 版本 | Dafny 4.4.0（由作者源码编译）、Z3 4.12.1、Boogie 3.0.11、.NET SDK 8.0.408 |
| 运行方式 | 目标框架 net6.0，本机仅有 8.0 运行时，靠 `DOTNET_ROLL_FORWARD=LatestMajor` 运行 |
| 验证基线 | `examples/listing-1.1-example.dfy`、`examples/abs-ok.dfy` 通过；`examples/listing-1.2-abs-bug.dfy` 在第 10 行报后置条件失败 |
| 故障定位 | 已跑通：`results/faultloc/abs-bug-suspicious-lines.txt` = `10`，与人工判断的 bug 行一致 |
| 必要适配 | 上游 `APR.cs:42` 无条件构造 GPT-4o，无 API Key 即崩溃，导致故障定位无法运行；已用 `patches/0001-apr-local-adapter.patch` 增加开关（不改算法） |

细节、四个构建问题与处置方式见 [`docs/environment-setup.md`](docs/environment-setup.md)。

### 故障定位复现结果（Stage 2 / Stage 3 已完成）

在作者数据集的 `hints_removed` 子集上，用作者改造的 Dafny 4.4.0 对 447 个有效真值样例逐个跑故障定位（另有 1 条无效 check 记录），指标与论文一致：可疑行集合是否包含原始 bug 行。

| 指标 | 结果 |
|---|---|
| 可疑行集合与作者数据表 `Fault_Loc` 完全相同 | 401 / 447 = **89.7%** |
| 集合一致子集中的定位命中率 | 368 / 401 = **91.8%**（作者表自身全量命中率 409/447 = 91.5%，分母不同） |
| 全量定位命中率 | 382 / 447 = **85.5%**（只算有输出的 440 个：86.8%） |
| 真值独立校验 | 与 `Original_Code` 逐行 diff，**433 个可独立校验的有效样例全部一致** |
| 路径数 ≥ 11 时与作者的一致率 | 75.0%（1–10 条路径为 89.8%–100%） |

三点结论：

1. 结果一致性：401 个样例的可疑行集合与作者完全相同；其中本次命中 368 个（91.8%）。该子集结果说明相同输入集合上定位结果一致，但不能将子集命中率等同于作者全量命中率。
2. 46 个集合不一致样例中，本次命中 14 个（30.4%），作者命中 41 个（89.1%）；差异可分三层：6 个无输出（其中 3 个 900 秒仍未验证完，作者同样缺该 3 条）、7 个路径数 ≥ 11、33 个求解器超时边界。
3. 定位缺陷可落到代码行：`VerifyProgram.cs:115` 用字符串包含匹配编号（`"check_10".Contains("0")` 为真），路径数 ≥ 11 时系统性错位——`examples/many-branches.dfy` 真值第 16 行，输出为 6。

机制分析见 [`docs/fault-localization-analysis.md`](docs/fault-localization-analysis.md)，批量实验与差异归因见 [`docs/fault-loc-results.md`](docs/fault-loc-results.md)。

### 修复复现结果（Mistral 7B / `hints_removed`）

使用原论文本地模型 Mistral 7B Instruct v0.2（`Q4_K_M`，LM Studio 4096 上下文）对 447 个有效样例完成候选生成和作者版 Dafny 验证：

| 指标 | 结果 | 论文 Mistral 7B |
|---|---:|---:|
| Repair Success Rate | **195 / 447 = 43.62%** | 42.73%（191 / 447） |
| 论文口径平均尝试次数 | **1.231** | 1.34 |
| 第 1 / 2 / 3 次成功分布 | 160 / 25 / 10（82.05% / 12.82% / 5.13%） | 表 1 全部模型为 81.09% / 12.93% / 5.99% |
| 真实故障行命中率 | 176 / 195 = 90.26% | 论文未单列 Mistral 数值 |

当前完成了 Mistral 7B 的完整 `hints_removed` 实验；GPT-4o mini 因 API 无法开通、Llama 3 和 Llemma 7B 因本地权重未准备，未纳入本次全量结果。

正式汇总与实验清单见 [`results/repair/mistral7b-hints-removed/`](results/repair/mistral7b-hints-removed/)，完整分析见 [`docs/repair-experiment-results.md`](docs/repair-experiment-results.md)。

## 三、仓库目录规划

```text
dafny-arithmetic-repair/
├── README.md                 # 项目说明
├── docs/                     # 论文阅读笔记、复现方案与环境记录
│   ├── paper-notes.md        # 论文阅读笔记
│   ├── reproduction-plan.md  # 复现计划
│   ├── team-responsibilities.md   # 团队分工
│   ├── environment-setup.md  # 环境搭建与验证基线记录
│   ├── verification-interface.md      # 运行与验证接口说明（环境变量、返回码、产物）
│   ├── fault-localization-analysis.md  # 故障定位机制分析（状态计算 → 蕴含式 → 可疑行）
│   ├── fault-loc-results.md  # 数据集批量定位实验结果与差异归因
│   ├── llm-repair-analysis.md  # 成员 A：LLM 修复流程分析
│   ├── llm-repair-module.md    # 成员 A：模块、运行与指标说明
│   ├── repair-experiment-results.md  # Mistral 7B 全量修复实验与论文对比
│   ├── demo-script.md        # 8 分钟演示脚本（含各幕标准输出与翻车预案）
│   └── license-check.md      # 上游许可核查与引用声明
├── configs/                  # 原论文模型注册表
├── prompts/                  # 论文 Listing 1.5 Prompt 模板
├── src/dafny_repair/         # 成员 A 的 LLM 修复核心模块
├── tests/                    # 成员 A 离线单元测试
├── patches/                  # 对作者原始实现的本地适配补丁
│   ├── 0001-apr-local-adapter.patch
│   └── 0002-apr-validation-isolation.patch
├── scripts/                  # 环境搭建与运行脚本
│   ├── lib/                  # 路径解析辅助函数
│   │   ├── apr-paths.ps1
│   │   └── apr_paths.py
│   ├── setup-dafny.ps1       # 一键：下 Z3 → 绕过 Gradle → restore → build
│   ├── run-dafny.cmd         # Dafny verify；禁用 LLM 修复，但失败时仍可能触发定位
│   ├── run-faultloc.cmd      # 只跑验证 + 故障定位（跳过 LLM）
│   ├── run-repair.py         # 成员 A 原论文 LLM 修复入口
│   ├── run-repair.cmd        # Windows 包装入口
│   ├── run-batch-repair.py   # A-1 批量修复实验入口
│   ├── summarize-repair.py   # A-2 修复指标汇总入口
│   ├── test-member-a.cmd     # 成员 A 离线测试入口
│   ├── batch-faultloc.ps1    # 数据集批量定位（独立工作目录，可并行）
│   ├── rebuild-from-runs.ps1 # 从工作目录重建结果表（免重跑）
│   ├── rerun-stuck.ps1       # 补齐无输出样例（带超时，规避文件名空格）
│   ├── validate-gt.py        # 用 diff 独立校验真值行
│   └── analyze-faultloc.py   # 分桶统计与错例清单
├── src/                      # 项目实现代码（后续阶段）
├── examples/                 # Dafny 示例程序
│   ├── listing-1.1-example.dfy    # 论文 Listing 1.1，验证通过
│   ├── abs-ok.dfy                 # abs 正确实现
│   ├── listing-1.2-abs-bug.dfy    # 论文 Listing 1.2，验证失败
│   └── many-branches.dfy          # 11 条返回路径，暴露编号匹配缺陷
├── tests/                    # 测试代码
├── experiments/              # 实验脚本与配置
└── results/                  # 实验结果
    ├── faultloc/             # 故障定位输出
    │   ├── abs-bug-suspicious-lines.txt   # 可疑行 = 10
    │   ├── abs-bug-check-lemmas.dfy       # 自动生成的 check_i lemma
    │   └── many-branches-suspicious-lines.txt  # 可疑行 = 6（真值 16，错位实证）
    ├── dataset/              # 批量实验产物
    │   ├── faultloc_repro.csv        # 448 条原始记录（447 条有效真值样例）
    │   ├── faultloc_t20_sensitivity.csv  # `-t 20` 敏感性实验（48 个差异样例）
    │   ├── faultloc_stats.md         # 分桶统计与错例摘要
    │   └── faultloc_mismatch.csv     # 与作者不一致的样例清单
    └── repair/
        └── mistral7b-hints-removed/  # Mistral 7B 全量修复实验
            ├── repair_summary.csv
            ├── repair_summary.md
            └── experiment_manifest.json
```

以上为当前实际结构与后续规划。作者的完整实现（`dafny/`、`dataset/` 等，共约 4.9 万个文件）不入库，按第五节的上游地址克隆后套用 `patches/` 中的补丁即可复现。

**脚本不含任何绝对路径**：所有脚本通过环境变量 `APR_WORKDIR` 或自动探测定位上游仓库，支持"克隆到本仓库 `upstream\`"、"与本仓库同级"、"上级两级"等多种布局；克隆后无需改脚本即可直接运行。

```bat
:: 可选：显式指定上游根目录（不设也能自动探测）
set APR_WORKDIR=<盘符>:\path\to\APRepair-of-Arithmetic-Programs-in-Dafny-using-LLMs-main
scripts\run-dafny.cmd --version
scripts\run-faultloc.cmd verify examples\listing-1.2-abs-bug.dfy
```

## 四、复现原则

1. **以论文为依据：** 核心算法、实验设置和评价指标应尽量与论文保持一致。
2. **先检查原始实现：** 如果作者公开了代码和实验制品，优先分析并尝试运行，避免在不了解原方法的情况下重复造轮子。
3. **明确区分复现与改进：** 对模型、数据集、参数或实现方式所做的改动，都需要单独记录，不能将改进实验直接描述为原论文结果。
4. **保证实验可追溯：** 记录工具版本、模型名称与版本、提示词、运行参数、验证日志和实验结果。
5. **保护密钥：** API Key、访问令牌和其他凭据不得提交到 GitHub；本地配置文件应加入忽略规则。
6. **谨慎解释验证结果：** Dafny 验证通过代表满足当前形式化规格，不自动等同于修复符合所有真实需求。

## 五、相关资料

- [论文预印本（arXiv）](https://arxiv.org/abs/2507.03659)
- [论文正式出版 DOI](https://doi.org/10.1007/978-3-032-10444-1_16)
- [作者公开实现仓库](https://github.com/VeriFixer/APRepair-of-Arithmetic-Programs-in-Dafny-using-LLMs)
- [Dafny 官方网站](https://dafny.org/)
- [Dafny 官方文档](https://dafny.org/dafny/)

## 六、团队分工

项目成员的模块职责、共同任务与协作阶段见：[团队分工说明](docs/team-responsibilities.md)。

## 七、许可与引用

- **上游实现未声明许可证**（仓库根目录只有 `README.md`）：本仓库因此**不分发**上游源码与数据集，`dafny/`、`dataset/`、`dataset_bugs_C#/` 均列入 `.gitignore`，按上游地址克隆后套用 `patches/` 即可复现。
- 随上游分发的 Dafny 源码为 **MIT**（`dafny/LICENSE.txt`，© Microsoft）；数据集派生自 DafnyBench（`sun-wendy/DafnyBench`）。
- 本仓库只提交自己产出的文档、脚本、示例与实验结果；`patches/` 中以补丁形式记录必要的本地适配，不整体复制上游代码。
- 核查明细与后续风险见 [`docs/license-check.md`](docs/license-check.md)。

引用：

- V. Wu, A. Mendes, A. Abreu. *Specification-Guided Repair of Arithmetic Errors in Dafny Programs using LLMs.* SEFM 2025.
- 作者实现：<https://github.com/VeriFixer/APRepair-of-Arithmetic-Programs-in-Dafny-using-LLMs>
- 基准数据集：DafnyBench，<https://github.com/sun-wendy/DafnyBench>
