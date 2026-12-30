# LLM 修复流程分析（成员 A）

> 论文：*Specification-Guided Repair of Arithmetic Errors in Dafny Programs using LLMs*
> 论文预印本：`D:\Dafny\2507.03659.pdf`
> 作者实现：`VeriFixer/APRepair-of-Arithmetic-Programs-in-Dafny-using-LLMs`
> 固定基线提交：`483e6652bf44f46167bad8a4fd805568d123bbff`
> 当前范围：只复现论文原始方法，不实现 DeepSeek 模型替换。

## 1. LLM 在整体流程中的位置

作者实现中，修复模块位于故障定位与 Dafny 验证之间：

```text
Dafny 验证失败
  -> CliCompilation 收集失败成员 failMethods
  -> 创建 APR.APR
  -> FaultLocalization 计算可疑语句
  -> 得到 Dictionary<Declaration, HashSet<int>> Susp_Stmt
  -> Repair.UpdateSusp_Stmt(Susp_Stmt)
  -> 对每个可疑行构造 Prompt
  -> 调用原论文模型生成候选修复
  -> 替换目标行并写入 check.dfy
  -> 再次调用 Dafny 验证
  -> 通过则输出修复，否则最多重试 3 次
```

对应源码入口：

| 环节 | 源码位置 | 作用 |
| --- | --- | --- |
| 进入 APR | `dafny/Source/DafnyDriver/CliCompilation.cs:268-270` | 原程序存在验证错误时创建 `APR` |
| 初始化修复器 | `dafny/Source/DafnyDriver/APR/APR.cs:37-43` | 默认创建 `RepairGPT4o` |
| 执行顺序 | `APR.cs:46-59` | 先故障定位，再把可疑行交给修复器 |
| 修复循环 | `APR/Model/RepairGPT4o.cs:69-93` | 逐成员、逐可疑行调用模型并验证 |
| API 与 Prompt | `APR/Model/APIModels.cs:46-73` | 构造 system/user 消息并解析模型响应 |

与论文 4.2 节和 5.2 节一致，模型只接收带 `//buggy line` 标记的程序，并被要求返回该行的替换内容；候选是否有效由 Dafny 验证器决定，而不是由模型自行判断。

## 2. 输入与输出

### 2.1 修复模块输入

`APR` 从 `FaultLocalization.GetSusp_Statement()` 获得：

```csharp
Dictionary<Declaration, HashSet<int>> Susp_Stmt
```

其含义是“失败成员声明 -> 可疑行号集合”。修复阶段只处理 `Method`，与成员 B 分析的故障定位限制一致。

### 2.2 修复模块输出

找到通过 Dafny 验证的候选后，源码立即在控制台输出：

```text
<行号>: <模型返回的修复行>
```

作者的实验记录代码 `RepairToFile` 会写入：

```text
<从 0 开始的尝试次数>
<可疑行号>

<修复行>
```

因此读取实验结果文件时，实际尝试次数应计算为“首行数值 + 1”。

需要注意：当前四个原论文模型类中，只有 `RepairLlama3`、`RepairMistral7B` 默认启用了 `RepairToFile`；`RepairGPT4o` 和 `RepairLlemma7B` 中对应调用被注释。实验前必须统一这一配置，否则不同模型不会产生相同格式的结果文件。

## 3. 原论文模型与调用配置

论文 4.2 节和表 2 使用的模型，以及作者源码中的对应配置如下：

| 论文模型 | 源码类 | 源码模型标识 | 接入方式 |
| --- | --- | --- | --- |
| GPT-4o mini | `RepairGPT4o.cs` | `gpt-4o-mini-2024-07-18` | OpenAI API，读取环境变量 `OPENAI_API_KEY` |
| Llama 3 8B Instruct | `RepairLlama3.cs` | `LM Studio Community/Meta-Llama-3-8B-Instruct-GGUF` | 本地 LM Studio，`http://localhost:1234/v1` |
| Mistral 7B Instruct | `RepairMistral7B.cs` | `TheBloke/Mistral-7B-Instruct-v0.2-GGUF` | 本地 LM Studio，`http://localhost:1234/v1` |
| Llemma 7B | `ReparLlemma7B.cs` | `TheBloke/llemma_7b-GGUF` | 本地 LM Studio，`http://localhost:1234/v1` |

`APR.cs:42` 默认实例化 `RepairGPT4o`。作者 README 要求切换模型时直接修改 `APR.cs` 中的字段类型和构造语句。这是源码级切换，不是运行时模型选择。

仓库中另有 `RepairClaude2.cs`，但论文的修复实验没有使用 Claude 2，复现论文结果时不应把它计入实验模型。

本地模型的 OpenAI 兼容客户端使用固定 API Key 字符串 `lm-studio`，实际端点为：

```text
http://localhost:1234/v1
```

GPT-4o mini 使用 `OPENAI_API_KEY` 环境变量。任何真实密钥都不得写入源码、Issue、PR 或实验日志。

## 4. Prompt 构造

### 4.1 System 消息

`APIModels.cs:49-53` 的 system 消息与论文 Listing 1.5 一致，完整内容为：

```text
You are a software expert specializing in formal methods using the Dafny programming language.
You receive the following program where a verifier error message indicates an issue.
The error is due to a buggy line, which is marked with the comment "//buggy line".
Your task is to correct the buggy line to ensure the program verifies successfully.
Do not include explanations.
Return only fixed line.
Here is the code:
```

它包含论文 5.2 节总结的五部分：角色设定、上下文说明、任务目标、错误行说明和输出要求。

### 4.2 User 消息

`APIModels.cs:54-57` 把程序源码与输出提示拼接为：

```text
<完整程序源码，其中目标行末尾带 //buggy line>

fixed line:
```

目标行由 `UtilsString.MarkBuggyLine` 标记（`UtilsString.cs:171-183`）：

1. 读取原始 Dafny 文件的全部行；
2. 在指定行末尾追加 ` //buggy line`；
3. 使用系统换行符重新拼接完整文件。

### 4.3 生成参数

`APIModels.cs:59-60` 对所有模型统一使用：

```json
{
  "temperature": 0.7,
  "max_tokens": 30
}
```

论文第 11 页明确说明了将输出限制为 30 token 的原因：控制调用成本和运行时间，并促使模型只返回短修复。

## 5. 单次修复与重试验证

`Repair()` 的核心逻辑在四个模型类中基本相同：

```text
遍历 Susp_Stmt
  遍历当前成员的可疑行
    最多执行 3 次：
      重新读取原文件并在当前行添加 //buggy line
      调用 LLM 生成候选
      从响应中提取代码
      将原文件目标行替换为候选，写入 check.dfy
      调用 Dafny 验证 check.dfy
      若错误数和失败成员数均为 0：
        输出修复并结束 Repair
      否则尝试次数加 1
```

对应实现见：

- `RepairGPT4o.cs:69-93`
- `RepairLlama3.cs:69-93`
- `RepairMistral7B.cs:68-92`
- `ReparLlemma7B.cs:68-92`

验证结果判定位于各模型类的 `VerifyCheckFile()`：

```csharp
if (compilation.GetErrorCount() > 0 || verify.Count > 0) {
  repair = false;
} else if (verify.Count == 0) {
  repair = true;
}
```

即只有 `check.dfy` 没有任何错误且没有失败成员时，候选修复才被接受。

## 6. 模型响应提取

`ExtractExpression` 使用以下正则（`RepairGPT4o.cs:113-129`，其他模型类相同）：

```regex
'''(.*?)'''|```(.*?)```|`(.*?)`|"(.*?)"
```

匹配优先级为：

1. 三单引号包裹；
2. 三反引号包裹；
3. 单反引号包裹；
4. 双引号包裹。

找到第一个非空捕获组就返回；完全未匹配时，将模型原始响应直接当作候选修复。

然后将目标行整体替换为候选内容（`UtilsString.ReplaceLineAndGetContent`，`UtilsString.cs:185-205`），并写入当前工作目录下的 `check.dfy`。原文件不会被修改。

## 7. 论文描述与源码实现的差异

阶段一复现应以作者源码的实际行为为准，同时明确记录以下差异：

| 项目 | 论文描述 | 作者源码实际行为 |
| --- | --- | --- |
| Prompt 上下文 | 论文 5.2 节称提示包含 method context | `FileWithBug` 传入的是完整 Dafny 文件，只标记目标行 |
| 验证错误信息 | system 消息提到 “verifier error message” | 请求中没有传入实际 Dafny 错误信息，只传入带标记的源码 |
| 成功后的行为 | 论文 8-9 页称成功候选加入列表并继续遍历其他可疑行 | `Repair()` 找到第一个通过验证的候选后立即 `return` |
| 失败重试 | 论文称返回 Prompt 生成以尝试获得更好的答案 | 每次重试重新发送相同的原始代码和 Prompt，不包含上次候选、验证结果或错误消息 |
| 可疑行顺序 | 论文 8 页称得到 ranked list of suspicious lines | 修复循环直接遍历 `Dictionary` 和 `HashSet`，修复模块内没有显式排序或评分 |
| 尝试次数输出 | 论文统计 1、2、3 次尝试 | 结果文件首行保存 `count`，值为 0、1、2，读取时应加 1 |
| 结果落盘 | 论文实验需要保存每个模型的修复 | 四个模型类中只有 Llama 3 和 Mistral 7B 默认启用 `RepairToFile` |

这些差异不改变“故障定位 -> Prompt -> 候选修复 -> Dafny 验证”的主流程，但会直接影响复现实验的行为和统计口径。

## 8. 额外实现风险

### 8.1 代码围栏可能未被正确清理

正则表达式会把 ```` ```dafny\nreturn -x;\n``` ```` 中三反引号之间的内容整体捕获为：

```text
dafny
return -x;
```

它没有去掉语言标识 `dafny`，也没有检查候选是否只有一行。因此模型若返回带语言标签的 Markdown 代码块，候选可能直接造成语法错误。

### 8.2 API 或解析异常不会进入普通重试

`Candidate()` 捕获异常后打印并重新抛出，`Repair()` 没有对模型调用或响应解析失败做异常处理。因此“最多 3 次”实际只覆盖“候选已生成并写入 `check.dfy`，但 Dafny 验证失败”的情况；网络错误、缺 Key、非法响应 JSON 等会直接终止流程。

### 8.3 `check.dfy` 使用共享固定文件名

每次尝试都把候选程序覆盖写入当前工作目录的 `check.dfy`。因此批量运行必须为每个样例使用独立工作目录，不能并行共享当前目录。

### 8.4 修复成功即停止

由于 `Repair()` 在第一个验证通过的候选处立即返回，无法用当前实现统计“同一程序中的全部有效候选”。这与论文 8-9 页“收集有效补丁列表”的描述不一致。

## 9. 当前复现结论

1. 原论文修复模块的核心输入是成员 B 输出的“成员声明 -> 可疑行号集合”。
2. 原论文使用 GPT-4o mini、Llama 3、Mistral 7B、Llemma 7B 四类模型；默认启动项是 GPT-4o mini。
3. Prompt 明确要求模型只返回修复后的单行代码，参数为 `temperature=0.7`、`max_tokens=30`。
4. 每个可疑行最多尝试 3 次，候选必须经过 Dafny 验证，验证通过才接受。
5. 当前源码的重试是无反馈重试，且成功后立即结束；不能直接按论文文字假定额外行为已经实现。
6. 当前阶段不加入 DeepSeek 或通用多模型改造，先忠实记录并复现上述原始流程。

## 10. 实现与验证状态

已基于本分析完成独立模块 `src/dafny_repair/`：

1. Prompt、`//buggy line` 标记和候选行替换均已用最小 Dafny 样例测试。
2. `ExtractExpression` 已覆盖纯代码、单引号、双引号、单反引号、三反引号、带 `dafny` 标签、多行及空响应风险。
3. 已用假模型和假验证器验证“最多 3 次尝试、成功后立即停止、异常直接终止、三次失败后转下一行”的源码语义。
4. 已实现 GPT-4o mini 与 LM Studio 三类本地原论文模型的调用适配，并锁定原始模型标识和参数。
5. 已与成员 B 的 `results/faultloc/<源文件名>.txt` 文本输出对接，支持分号分隔的可疑行号。

仍需在提供原论文模型访问条件后完成：

1. 使用真实 GPT-4o mini API Key 或 LM Studio 本地模型运行最小 smoke test。
2. 应用 `0001`、`0002` 补丁并构建作者版 Dafny 后，与成员 B 做一次“定位 -> 修复 -> 验证”的完整联调。
