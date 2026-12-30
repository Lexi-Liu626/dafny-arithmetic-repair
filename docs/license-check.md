# 上游许可核查与引用声明

核查对象：作者公开实现 `VeriFixer/APRepair-of-Arithmetic-Programs-in-Dafny-using-LLMs`，以及其中随仓库分发的 Dafny 源码与数据集。核查依据是本地解压出的完整仓库内容（含 `README.md`、`dafny/LICENSE.txt`、`dataset/README.md`、`bash/` 脚本）。

## 1. 核查结果

| 对象 | 许可状态 | 依据 |
| --- | --- | --- |
| APRepair 仓库本体（`APR/`、`bash/`、`README.md` 等） | **未声明许可证**。仓库根目录只有 `README.md`，没有 `LICENSE` / `COPYING` | 根目录文件清单；无 SPDX 声明 |
| 随仓库分发的 Dafny 源码（`dafny/`，5,069 文件） | **MIT**（Copyright © Microsoft Corporation） | `dafny/LICENSE.txt` 首行即为 `MIT License` |
| 数据集（`dataset/`，DafnyBench 派生） | 上游未单独声明；原始基准为 DafnyBench（`sun-wendy/DafnyBench`），变异规则另引用 Clover | `dataset/README.md` 第 9、25 行的出处说明 |

按著作权默认规则，"未声明许可证"意味着**保留所有权利**，不能视为可自由再分发。

## 2. 本仓库的处置

1. **不再分发上游源码与数据集**：`dafny/`、`dataset/`、`dataset_bugs_C#/` 全部列入 `.gitignore`，本地按上游地址克隆后套用补丁即可复现（README §三、§五已说明）。
2. **只提交自己的产出**：文档、脚本、示例程序、逐条实验结果 CSV、统计与错配清单，均为本项目的原创内容或对公开数据的统计结果。
3. **补丁的定位**：`patches/0001-apr-local-adapter.patch` 记录的是"为了让上游在本机跑起来"的最小改动（3 文件 5 处），属于事实性修改说明，不包含上游代码的整体复制；如需分发上游代码本体，仍应获得作者许可。
4. **数据引用**：本仓库不复制数据集文件，仅在 `results/dataset/` 给出由实验产生的统计结果，并在 README 标注上游仓库与论文出处。

## 3. 引用

- 论文：V. Wu, A. Mendes, A. Abreu. *Specification-Guided Repair of Arithmetic Errors in Dafny Programs using LLMs.* SEFM 2025. DOI: [10.1007/978-3-032-10444-1_16](https://doi.org/10.1007/978-3-032-10444-1_16)，预印本 [arXiv:2507.03659](https://arxiv.org/abs/2507.03659)
- 实现：<https://github.com/VeriFixer/APRepair-of-Arithmetic-Programs-in-Dafny-using-LLMs>
- 基准数据集：DafnyBench，<https://github.com/sun-wendy/DafnyBench>
- Dafny：<https://dafny.org/>（MIT）

## 4. 待办与风险

- 若后续需要把上游源码或数据集一并分发（例如打包课程提交包），必须先联系作者确认许可；当前做法是在仓库内只保留补丁与自己的产物。
- 上游若后续补充 `LICENSE`，以作者声明为准，本页结论随之更新。
- 本仓库自身面向课程学习与复现，未声明对外许可；如需公开分发，建议单独添加 LICENSE 并注明上述第三方归属。
