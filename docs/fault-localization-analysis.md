# 故障定位模块分析（Dafny 验证侧）

> 对应论文 4.1 节 "Fault Localization using Hoare Logic" 与作者实现 `Source/DafnyDriver/APR/`。
> 记录日期：2026-12-30。所有结论均已在本机 Dafny 4.4.0 + Z3 4.12.1 上实测。

## 1. 论文方法 ↔ 代码对应

论文 Fig.1 的故障定位框（Hoare Calculations → Lemma Construction → Z3 Verification → Suspicious Lines）在实现中逐步对应：

| 论文步骤 | 代码位置 | 作用 |
|---|---|---|
| 原程序验证，收集失败成员 | `CliCompilation.cs:141,178,270` | 验证出错时把失败的 `ICanVerify` 存入 `failMethods`，随后 `new APR.APR(...)` |
| 入口 | `APR/APR.cs:51-55` | `ExecuteFaultLocalization()` → `FaultLocalization.ComputeProgram()` |
| Hoare 计算 | `APR/FaultLocalization.cs:100-107` | 从 `m.Req/m.Ens` 起，对方法体每条语句调 `ProgramStatement.ComputeState` |
| 状态归一 | `FaultLocalization.cs:53-56` | `UpdateEntailment()` + `NormalizeEntailmentInvariant()` |
| Lemma 构造 | `APR/VerifyProgram.cs:163-185` | 每个蕴含式写成 `lemma check_i(...)` 的 requires/ensures |
| Z3 验证 | `VerifyProgram.cs:151-161` → `APR/MyCliCompilation.cs:139-290` | 生成 `check.dfy` 并再次调用验证器 |
| 可疑行反查 | `VerifyProgram.cs:99-149`、`:70-86` | 由失败 lemma 名反推蕴含式下标，收集语句行号 |

## 2. 状态的数据结构：析取范式

`StatementContext.cs:33-38` 的注释给出了约定：

- `List<StateCondition>`：一条执行路径上的条件合取（∧）；
- `List<List<StateCondition>>`：多条路径的析取（∨）。

因此"程序状态"实际是**路径条件集合**：if-else 产生 2 条路径，n 个互斥分支产生 n 条路径。这解释了为什么 `abs_bug` 会生成 `check_0`（then 分支）与 `check_1`（else 分支）两个 lemma。

`StateCondition`（`StateCondition.cs:31-44`）是三元组：条件表达式 `Condition`、所属语句 `stmt`、以及定位用的标记 `IsVerified`；另有 `StmtState` 区分 `REQUIRE/ENSURE/ELSE/INVARIANT/RETURN/BREAK/CONTINUE`。

初始状态在 `ProgramStatement.cs:43-50` 构造：**每条 `requires` 变成一个 `StateCondition`，`StmtState = REQUIRE`，且 `IsVerified = true`**——即前置条件被无条件视为成立，永不参与定位。

## 3. 各类语句的状态转移规则

| 语句 | 代码 | 规则 |
|---|---|---|
| 赋值 `lhs := rhs` | `StatementContext.cs:76-214` | 生成条件 `lhs == rhs`，标记 `Update = true`，追加到每条路径 |
| 重复赋值同一变量 | `StatementContext.cs:216-265` | 把此前所有 update 条件中的该变量**代换**为新右值，并删除旧条件。注释说明理由：验证器不接受同一变量的两个定义（`s:=1+2` 后 `s:=s+1` 需合并为 `s == 1+2+1`） |
| `if` 分支 | `StatementContext.cs:57-66` | 状态先复制，再追加 guard 本身作为条件 |
| `else` 分支 | `StatementContext.cs:470-482`（`"ELSE"`） | 追加 `!(guard)`，`StmtState = ELSE` |
| if/else 合并 | `ProgramStatement.cs:621-660` | 结束时 `StateBefore = then 路径 ∪ else 路径` |
| `return` | `ProgramStatement.cs:459-466` | 先处理 `HiddenUpdate`（返回值写入 out 形参），再把最后一批条件标为 `RETURN`；`UpdateStateAfter`（`StatementContext.cs:516-545`）遇到 `RETURN` 不再追加，即**返回后状态冻结** |
| `while` 进入 | `StatementContext.cs:414-425` | 清掉非 `REQUIRE` 条件，追加循环 guard |
| `while` 退出 | `StatementContext.cs:508-514` + `ProgramStatement.cs:488-493` | 再次清掉非 `REQUIRE` 条件，追加 `!guard`，然后把不变式并入状态 |

注意 `while` 出口把"循环体算出的状态"全部丢弃、只保留不变式，这是标准 Hoare 规则（循环体内部状态不能带到出口），也是 `FaultLocalization.cs:52-59` 只支持 `Method`、对循环体内部语句无法单独定位的结构性原因。

## 4. 蕴含式的生成

`ProgramStatement.UpdateEntailment()`（`:662-692`）：对**每条路径**生成一个 `Entailment`，其中
LHS = 该路径上所有条件的合取，RHS = 该方法全部 `ensures`。

循环不变式另有三个阶段（`UpdateEntailment(invariants, proof)`，`:699-737`），对应论文 2 节引用的 Hoare while 规则：

| proof | LHS | RHS | 对应 |
|---|---|---|---|
| 1 | 进入循环前状态 | 不变式 | initialization `P → I` |
| 2 | 不变式 ∧ guard ∧ 循环体状态 | 不变式 | maintenance `{I ∧ B} S {I}` |
| 3 | 不变式 ∧ ¬guard | `ensures` | termination `(I ∧ ¬B) → R` |

`NormalizeEntailmentInvariant()`（`:113-150`）针对不变式做等式代换（把 `x == e` 形式的 LHS 代入 RHS 后删除该 LHS），目的是避免"同一变量两个互相冲突的 requires"导致 Z3 直接判定不可满足——这也是后面定位准确性的隐患之一。

## 5. Lemma 构造与验证

`VerifyProgram.EntailmentsToString()`（`:163-185`）把第 i 个蕴含式渲染成：

```dafny
lemma check_i(<方法输入形参>)
  requires <LHS 条件…>
  ensures  <RHS 条件…>
{ <verification statements> }
```

随后 `VerificationFile()`（`:151-161`）在源文件 `decl.EndToken` 位置插入这段文本，写入**当前工作目录**的 `check.dfy`，再用 `MyCliCompilation` 重新验证，取回失败的 lemma 列表。命名 `check_i` 是后续反查的唯一凭据。

## 6. 可疑行的确定

`VerifyProgram.ComputeResultEntailment()`（`:99-149`）：

1. 从失败 lemma 中筛出名字含 `check` 的，按 `FullDafnyName.Split('_')[1]` 解析出的数字排序（`:102-107`）；
2. 遍历所有蕴含式下标 i，若 `failMeth.FullDafnyName.Contains(i.ToString())` 则把第 i 条蕴含式的 LHS 条件标为"未验证"（`:113-133`）；
3. 例外：`REQUIRE` 类条件强制置为已验证；`ELSE` 类条件则看它对应的 if 条件是否已验证（`:120-131`）；
4. `SuspiciousStatementLineLst()`（`:70-86`）收集所有未验证条件所属语句的**起始行号**，作为可疑行集合。

因为 LHS 条件的 `stmt` 就是生成该条件的语句，所以"哪个条件没验证"能反推到"哪条语句"——这就是整套静态定位的落点。

## 7. `abs_bug` 全流程手算对照（已实测）

程序（`examples/listing-1.2-abs-bug.dfy`）：

```dafny
method abs_bug(x: int) returns (res: int)
  ensures x >= 0 ==> res == x
  ensures x < 0 ==> res == -x
{
  if x >= 0 { return x; }            // 第 8 行
  else { return x * 1; }             // 第 10 行
}
```

| 阶段 | then 路径 | else 路径 |
|---|---|---|
| 初始 | `{requires 两条}`（标 REQUIRE、已验证） | 同左 |
| if guard | `+ (x >= 0)` | `+ !(x >= 0)`（ELSE 类） |
| return 的 HiddenUpdate | `+ res == x`，状态冻结 | `+ res == x * 1`，状态冻结 |
| 生成的 lemma | `check_0: requires x>=0; requires res==x` | `check_1: requires !(x>=0); requires res==x*1` |
| Z3 结果 | 通过（`res==x` 且 `x>=0` 可推出 `x>=0 ==> res==x`；第二条 `x<0 ==> ...` 前件假） | **失败** |
| 可疑行 | — | 第 10 行（`res == x*1` 所属语句） |

实测：`results/faultloc/abs-bug-suspicious-lines.txt` = `10`，与人工判断一致。该样例局部定位正确。

## 8. 实测发现的缺陷：蕴含式编号用 `Contains` 匹配会错位

`VerifyProgram.cs:105` 解析 `check_10` 得到数字 10，但 `:115` 的匹配是

```csharp
failMethOrd[index_failMethods].FullDafnyName.Contains(i.ToString())
```

字符串包含关系而非下标相等。于是当失败的是 `check_10` 时，`"…check_10".Contains("0")` 为真，
第 0 条蕴含式被错误标记为未验证，而真正的第 10 条从未被匹配（`index_failMethods` 已自增）。

**实验验证**（`sandbox/03_many_branches.dfy`）：11 个互斥返回路径，只有最后的 else 分支写错：

```dafny
method many(x: int) returns (res: int)
  ensures res == 100
{
  if x == 0 { return 100; }        // 第 6 行
  …  // x == 1 … x == 9 全是 return 100
  else { return 999; }             // 第 16 行，唯一 bug
}
```

实测结果：

- `check.dfy` 生成 `check_0` ~ `check_10` 共 11 个 lemma；
- 原程序验证在第 16 行报错；`check.dfy` 中验证失败的是 `check_10`；
- **故障定位输出 = `6`**（即第 6 行 `if x == 0 …`），真 bug 在第 16 行。

也就是说：只要失败蕴含式的编号包含其它蕴含式编号的数字（`10` 含 `0`、`11` 含 `1`、`12` 含 `1`/`2`），定位结果就会指向错误语句，且被误指的语句往往是**完全无关的正确代码**。这直接影响论文声称的 89.7% 定位成功率在路径数 ≥ 11 的方法上的可复现性。

修正方向（未实施）：把匹配改为按解析出的整数下标精确比较，例如
`int.Parse(failMeth.FullDafnyName.Split('_')[1]) == i`，并校验解析异常。

## 8b. 实测发现的缺陷二：连续赋值把真 bug 行“代换掉”

样例 `Prog-Fun-Solutions…mockExam2_p2_no_hints_1`（真值第 11 行 `r := r - -2 * s + 4`），工具只输出 `13`。

它生成的 `check_0` 里只剩：

```
requires r == s - 3
requires s == r
ensures r == X && s == Y
```

第 11 行产生的 `r == r - -2*s + 4` 已经不在了：`StatementContext.cs:216-265` 在再次给 `r`、`s` 赋值时，把含这两个变量的旧条件代换后**删除**，第 12、13 行连续覆盖后，只剩第 13 行交换语句的条件。于是“唯一可疑行”落在一条正确代码上。

推论：**bug 行后面若紧跟对同一组变量的重新赋值，该行就必然定位不到**。这是状态表示与算法绑定的漏报来源，与求解器是否超时无关。

## 9. 其他实现层面的限制

1. **只处理 `Method`**：`FaultLocalization.cs:52-59` 的 switch 对 `Function`、`Lemma` 等直接打印类型并跳过。
2. **`check.dfy` 覆盖问题**：`VerifyProgram.cs:200-204` 用 `Directory.GetCurrentDirectory()` 写文件，批量运行时多文件互相覆盖，必须串行。
3. **单 bug 假设**：多路径同时失败时，`index_failMethods` 单向自增、`Contains` 匹配，只能覆盖部分失败蕴含式。
4. **行号粒度**：输出的是 `tmp.RangeToken.line`，即语句起始行；`return x * 1;` 这类单行语句尚可，跨行语句只能给出首行。
5. **`ELSE` 条件的特殊处理**（`:123-131`）依赖"if 条件本身已验证"这一前提；若 guard 本身可疑，该路径会被判为不可疑。
6. **异常静默**：`FaultLocalization.cs:58-60` 对不支持的类型只 `Console.WriteLine`，不报错、不计数，容易让人误以为"没有可疑行"。

## 10. 结论

- 作者实现确实按论文 4.1 节实现了"状态计算 → 蕴含式 → lemma → Z3 → 可疑语句"的静态定位链路，`abs_bug` 这类单路径失败的小样例上定位准确；
- 但编号解析用字符串包含匹配，在路径数达到 11 时会出现系统性错位，属于可复现的实现缺陷，不是理论问题；
- 因此后续实验（`docs/03-验证结果记录.md`）在统计定位准确率时，必须按方法路径数分层报告，否则会把该缺陷混入"模型/方法能力"的结论。

## 11. 全量数据上的印证（阶段 3）

448 个 DafnyBench 样例跑完后：

- 402 个样例的可疑行集合与作者数据表**完全相同**，该子集命中率 91.5%，与作者自证 91.5% 相等 → 工具行为被忠实复刻；
- 46 个差异样例中，7 个路径数 ≥ 11（对应 §8 的编号缺陷）、6 个无输出、33 个属求解超时边界；
- 路径数 ≥ 11 的 28 个样例里，与作者一致率 75.0%，明显低于 1–10 条路径的 90% 档，与 §8 的触发条件吻合。
