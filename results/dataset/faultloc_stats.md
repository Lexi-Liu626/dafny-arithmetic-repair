# 阶段 3 统计：DafnyBench（hints_removed）批量故障定位复现

- 样本数：**448**（`fault_loc_table.csv` 中能在 `All_Bugs_Code/Code` 找到对应 .dfy 的全部条目）
- 运行方式：Dafny 4.4.0 + Z3 4.12.1，`APR_REPAIR_OFF=1`，每样例独立工作目录、`APR_FAULTLOC_DIR` 独立，6 路并行
- 真值：表中 `Line` 列（人工/变异注入记录的 bug 行）；作者工具输出：`Fault_Loc` 列

## 1. 总体指标

| 指标 | 数值 |
| --- | --- |
| 真值行落在可疑集内（Hit） | 382/448 = **85.3%** |
| 可疑集与作者 `Fault_Loc` 完全一致 | 402/448 = **89.7%** |
| 平均可疑行数（本次 / 作者） | 2.9 / 2.86 |
| 平均定位占比 Fault_Loc_Percentage（本次 / 作者） | 78.29% / 76.78% |
| 可疑集恰为 1 行（论文 "100%" 类） | 178 个 |
| 可疑集为空（未产生输出） | 8 个 |
| Hit 率（分母只算有输出的 440 个） | 86.8% |

## 1b. 与作者数据表自身口径对照

| 口径 | 数值 |
| --- | --- |
| 作者 `Fault_Loc` 列自身命中其身真值（447 行有真值） | 409/447 = **91.5%**（论文 89.7% 为两数据集合计） |
| 本次复现命中率（448 行，无输出计为未命中） | 85.3% |
| 两者差值 | 6.2 个百分点 |

## 2. 按返回路径数（生成 lemma 数）分桶

| lemma 数 | 样例数 | Hit 数 | Hit 率 | 集合与作者一致率 | 平均可疑行数 | 平均占比 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 条路径 | 264 | 230 | 87.1% | 89.8% | 1.59 | 92.06% |
| 2-5 条 | 129 | 106 | 82.2% | 90.7% | 3.74 | 58.27% |
| 6-10 条 | 25 | 25 | 100.0% | 100.0% | 9.56 | 73.36% |
| >=11 条 | 28 | 21 | 75.0% | 75.0% | 5.61 | 50.73% |

**路径数 ≥ 11 的 28 个样例中，可疑集与作者不一致的有 7 个（25.0%）**；
这与阶段 2 发现的 `VerifyProgram.cs:115` 字符串包含匹配缺陷（`check_10`.Contains("0") 等）方向一致：路径数上两位数后编号解析错位，被误标"未验证"的蕴含式集合随之改变。

## 3. 按被变异表达式类型

| Type | 样例数 | Hit 率 |
| --- | --- | --- |
| int | 207 | 94.7% |
| void | 93 | 76.3% |
| int_int | 46 | 78.3% |
| real | 27 | 100.0% |
| bool | 26 | 88.5% |
| nat | 18 | 66.7% |
| real_real | 8 | 100.0% |
| nat_nat | 6 | 0.0% |
| int_int_int_int | 5 | 0.0% |
| array(real) | 3 | 100.0% |
| bool_int | 2 | 100.0% |
| int_bool | 2 | 0.0% |
| CircularArray | 2 | 100.0% |
| (空) | 1 | 0.0% |
| set(char) | 1 | 100.0% |
| seq(int) | 1 | 100.0% |

## 4. 错例明细（80 个，见 `faultloc_mismatch.csv`）

前 15 条（按 lemma 数降序）：

| 样例 | 真值行 | 本次可疑行 | lemma 数 | Hit | 与作者一致 |
| --- | --- | --- | --- | --- | --- |
| `CVS-Projto1_tmp_tmpb1o0bu8z_searchSort…` | 57 | `43;45;46;48;49;51;57` | 58 | True | False |
| `CVS-Projto1_tmp_tmpb1o0bu8z_searchSort…` | 51 | `43;45;46;48;49;51;57` | 58 | True | False |
| `CVS-Projto1_tmp_tmpb1o0bu8z_searchSort…` | 51 | `43;45;46;48;49;51;57` | 58 | True | False |
| `CVS-Projto1_tmp_tmpb1o0bu8z_searchSort…` | 57 | `43;45;46;48;49;51;57` | 58 | True | False |
| `CVS-Projto1_tmp_tmpb1o0bu8z_searchSort…` | 57 | `43;45;46;48;49;51;57` | 58 | True | False |
| `se2011_tmp_tmp71eb82zt_ass2_ex2_no_hin…` | 34 | `26;28;29;30;32;33;34;31` | 51 | True | False |
| `se2011_tmp_tmp71eb82zt_ass2_ex2_no_hin…` | 34 | `26;28;29;30;32;33;34;31` | 51 | True | False |
| `cs245-verification_tmp_tmp0h_nxhqp_Sor…` | 28 | `20;21;24;26` | 12 | False | True |
| `cs245-verification_tmp_tmp0h_nxhqp_Sor…` | 28 | `20;21;24;26` | 12 | False | True |
| `cs245-verification_tmp_tmp0h_nxhqp_Sor…` | 28 | `20;21;24;26` | 12 | False | True |
| `Formal-Methods-Project_tmp_tmphh2ar2xv…` | 18 | `22;24;26;28` | 12 | False | True |
| `Formal-Methods-Project_tmp_tmphh2ar2xv…` | 18 | `22;24;26;28` | 12 | False | True |
| `Formal-Methods-Project_tmp_tmphh2ar2xv…` | 30 | `22;24;26;28` | 12 | False | True |
| `Formal-Methods-Project_tmp_tmphh2ar2xv…` | 30 | `22;24;26;28` | 12 | False | True |
| `Dafny_Verify_tmp_tmphq7j0row_dataset_C…` | 13 | `9` | 4 | False | True |
