# 演示脚本：Dafny 与程序验证模块（8 分钟）

面向课程验收/答辩。全部命令在**仓库根目录**执行（`dafny-arithmetic-repair/`），终端用 PowerShell 或 cmd 均可。演示只跑单文件、串行，避免 `check.dfy` 被覆盖。

## 幕 0：环境成立（30 秒）

```bat
scripts\run-dafny.cmd --version
```

预期输出：`4.4.0`

说一句：这是**作者改造过的 Dafny 4.4.0**，不是官方发行版——正因为要它内部多出 `APR/` 那套故障定位代码，才必须自己编译。工程目标是 net6.0，本机只有 .NET 8 运行时，所以脚本里统一注入了 `DOTNET_ROLL_FORWARD=LatestMajor`。

## 幕 1：验证器是唯一的判据（90 秒）

```bat
scripts\run-dafny.cmd verify examples\abs-ok.dfy
scripts\run-dafny.cmd verify examples\listing-1.2-abs-bug.dfy
```

预期输出（第一条）：`Dafny program verifier finished with 1 verified, 0 errors`

预期输出（第二条，节选）：

```
examples\listing-1.2-abs-bug.dfy(10,4): Error: a postcondition could not be proved on this return path
10 |     return x * 1;   // <== 算术错误：应为 -x
examples\listing-1.2-abs-bug.dfy(5,20): Related location: this is the postcondition that could not be proved
5 |   ensures x < 0 ==> res == -x
Dafny program verifier finished with 1 verified, 2 errors
```

要点：**specification 是 oracle**。第 5 行 `ensures x < 0 ==> res == -x` 是规格，第 10 行 `return x * 1` 是实现，二者矛盾才暴露 bug——没有规格就没有“对错”。

## 幕 2：从“验证失败”到“可疑行”（120 秒）

```bat
scripts\run-faultloc.cmd verify examples\listing-1.2-abs-bug.dfy
type results\faultloc\listing-1.2-abs-bug.txt
```

预期：终端先出现 `[APRepair] APR_REPAIR_OFF=1: skip repair, run fault localization only.`，最后 `Dafny program verifier finished with 0 verified, 1 error`；txt 内容为 `10`。

同时打开自动生成的 `check.dfy`，指着末尾：

```dafny
lemma check_0(x: int, res: int)
  requires x >= 0
  requires res == x
  ensures res == -x
lemma check_1(x: int, res: int)
  requires !(x >= 0)
  requires res == x * 1
  ensures res == -x          // 这一条验证失败
```

一句话讲清原理：**每条返回路径生成一条 lemma，`requires` 是这条路径走到底时的程序状态，`ensures` 是后置条件**；哪条 lemma 失败，它 `requires` 里出现的语句行就是可疑行。`check_1` 的 `requires` 里有第 10 行的赋值式，所以输出 10，与人工判断一致。

## 幕 3：缺陷实证——路径数一多就错位（90 秒，重点）

```bat
scripts\run-faultloc.cmd verify examples\many-branches.dfy
type results\faultloc\many-branches.txt
findstr /n "res == 999" check.dfy
```

预期：`many-branches.txt` 内容是 **`6`**；但 `many-branches.dfy` 唯一写错的是**第 16 行**（`else { return 999; }`），第 6 行 `if x == 0 { return 100; }` 是正确代码。

`findstr` 会显示 `154:    requires res == 999`——真正失败的是 `check_10`（第 10 条蕴含式），工具却报第 6 行。

原因（打开源码对照，`dafny/Source/DafnyDriver/APR/VerifyProgram.cs`）：

- 第 105 行用 `Split('_')[1]` 正确取出编号；
- 第 115 行却用 `FullDafnyName.Contains(i.ToString())` 做**字符串包含**匹配，`"check_10".Contains("0")` 为真，于是第 0 条被误标，编号整体错位。

结论口径：**这是可复现的实现缺陷，不是理论问题**；单路径/少路径样例上定位准确，路径数 ≥ 11 时系统性错位。数据集中路径数 ≥ 11 的 28 个样例与作者结果的一致率只有 75%，其余桶是 90%–100%。

## 幕 4：规模与“复现得像不像”（90 秒，不现场跑）

不要现场跑 448 个（约 74 分钟）。直接展示已跑好的结果：

```bat
type results\dataset\faultloc_stats.md
```

三个数字按顺序讲：

| 数字 | 含义 |
| --- | --- |
| 402/448 = **89.7%** | 我们的可疑行集合与作者数据表**完全相同**的比例 |
| 该子集命中 **91.5%** | 与作者表自身命中率 409/447 = 91.5% 相等 → 工具行为被忠实复刻（连作者的漏报也复现） |
| 全量 **85.5%** | 与论文 89.7%（两数据集合计）对照；差额只来自 46 个差异样例 |

46 个差异分层：6 个无输出、7 个路径数 ≥ 11（幕 3 的缺陷）、33 个求解器超时边界。补一句已做的敏感性实验：按作者文档的 `-t 20` 重跑 48 个差异样例，一致只从 2 个升到 4 个，说明**差异主因不是超时上限**。

真值可信度：把每个 buggy 文件与 `Original_Code` 逐行 diff，**433/433 的原行号与数据表 `Line` 列一致**。

## 幕 5：边界与结论（60 秒）

- 循环体内的错误无法单语句定位：`while` 进出时清除非 `REQUIRE` 条件，只能通过不变式三阶段蕴含间接体现；
- 连续赋值会把真 bug 行“代换掉”：`r := …` 之后紧跟对同一变量的再赋值，旧条件被删除，可疑行落到后面那条正确语句上（`Prog-Fun-Solutions…mockExam2_p2` 真值 11，输出 13）；
- 本模块止于**可疑行输出**，修复（LLM 生成补丁）由其他模块承接；`APR_REPAIR_OFF=0` 时才需要 API Key。
- 许可：上游仓库未声明 LICENSE，因此本仓库只提交补丁、脚本与自己的实验结果，不分发上游源码与数据集。

## 现场准备清单

1. 提前把仓库拉到演示机，并把上游仓库放在以下任一位置：本仓库的 `upstream\` 子目录、与本仓库同级、或上级两级；也可直接 `set APR_WORKDIR=<上游根目录>`。
2. 演示前先跑一遍幕 1–幕 3，确认 `check.dfy`、`listing-1.2-abs-bug.txt`、`many-branches.txt` 都能生成。
3. 关掉其他 Dafny 进程，**一次只跑一个文件**（`check.dfy` 写在当前目录，会被覆盖）。
4. 打开 3 个窗口备用：终端、`check.dfy`、`results\dataset\faultloc_stats.md`。

## 翻车预案

| 风险 | 处理 |
| --- | --- |
| Z3 启动慢或超时（个别样例要几十秒） | 幕 1–3 用的都是小样例（2–3 秒），若卡住直接 Ctrl+C 重跑一次；再不行切到录屏 |
| 现场网络/环境差异 | 演示不依赖网络：Z3、Dafny 均已在本机就位；幕 4 只读文件 |
| 被问“为什么不用官方 Dafny” | 官方版没有 `APR/` 模块，故障定位代码只存在于作者改造的分支里 |
| 被问“89.7% 复现了吗” | 分清两个 89.7%：集合一致率 89.7%（我们 vs 作者），论文的 89.7% 是命中率且为两数据集合计；我们的命中率 85.5%，在 402 个一致样例上是 91.5% |
