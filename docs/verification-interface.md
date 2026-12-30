# 程序验证模块：Dafny 运行与验证接口说明

本模块对外只暴露两个入口：**普通验证**（判断程序是否满足规格）与**只定位**（验证 + 输出可疑行）。两者都是对作者改造版 `Dafny.exe` 的薄封装，算法不改，只在调用层做环境隔离。

## 1. 入口

| 入口 | 用途 | 关键行为 |
| --- | --- | --- |
| `scripts/run-dafny.cmd <file.dfy>` | Dafny 验证入口 | 调用 `verify`；禁用 LLM 修复，但验证失败时仍可能执行故障定位 |
| `scripts/run-faultloc.cmd <file.dfy>` | 只跑故障定位 | 置 `APR_REPAIR_OFF=1`，产出可疑行文件，不触碰 LLM |
| `scripts/batch-faultloc.ps1` | 数据集批量 | 每样例独立工作目录、可选 `-TimeLimit`、可并行 |

可执行文件：`dafny/Binaries/net6.0/Dafny.exe`（4.4.0）。求解器 Z3 4.12.1 需放在 `Binaries/z3/bin/z3-4.12.1.exe` 与 `Binaries/net6.0/z3/bin/z3-4.12.1.exe` 两处（`DafnyOptions.cs` 按 `z3-{DefaultZ3Version}.exe` 查找）。

## 2. 环境变量

| 变量 | 必需性 | 作用 |
| --- | --- | --- |
| `DOTNET_ROLL_FORWARD=LatestMajor` | **必需** | 工程 TargetFramework 为 net6.0，本机仅有 .NET 8 运行时 |
| `APR_FAULTLOC_DIR=<目录>` | 定位时必需 | 可疑行文件输出目录；源码里原值是占位串 `Path\To\Fault_Loc_List` |
| `APR_REPAIR_OFF=1` | 禁用 LLM 修复 | 跳过 `RepairGPT4o` 构造与补丁生成；不会关闭 `FaultLocalization`，验证失败时仍可能触发定位 |
| `APR_WORKDIR=<目录>` | 可选 | 覆盖默认的上游工程路径 |

## 3. 命令行

```
Dafny.exe verify [--verification-time-limit <秒>] <程序.dfy>
```

- `--verification-time-limit`：单目标求解上限。作者 README 与 `bash/` 下 5 个流水线脚本均写 **20**；默认值（30 秒）在本机更接近作者数据表（见 `docs/fault-loc-results.md` 的敏感性实验）。
- 只支持单文件调用；`check.dfy` 写在**当前工作目录**，多次运行会互相覆盖。

## 4. 返回码（`DafnyBackwardsCompatibleCli.cs:14`）

| 码 | 枚举 | 含义 | 本模块实测场景 |
| --- | --- | --- | --- |
| 0 | SUCCESS | 全部验证通过 | `listing-1.1`、`abs-ok` |
| 1 | PREPROCESSING_ERROR | 参数/预处理错误 | 文件名带空格被拆参 → `not a recognized option` |
| 2 | DAFNY_ERROR | 解析/类型/前置检查错误 | 基本类型错误、非法断言 |
| 3 | COMPILE_ERROR | 编译到目标语言失败 | 本模块不触发（只 `verify`） |
| 4 | VERIFICATION_ERROR | 存在验证失败（**预期结果**） | 绝大多数注入 bug 的样例 |
| 5 | FORMAT_ERROR | 代码格式化失败 | 不涉及 |

> 关键约定：**返回 4 不等于"出错"，而是"确实存在验证失败"**，此时可疑行文件才可能有内容；返回 0、1、2 时不要读取可疑行文件。

## 5. 产物

| 产物 | 位置 | 内容 |
| --- | --- | --- |
| `check.dfy` | 当前工作目录 | 原程序末尾追加 `lemma check_0…check_N`，每条对应一条返回路径的蕴含式 |
| `<程序名>.txt` | `APR_FAULTLOC_DIR` | 可疑行号，`;` 分隔，如 `10` 或 `20;21;24;26` |

无输出（文件不生成）的两种情况：该程序的所有 `check_i` 都验证通过；或该程序的失败点不在本工具支持的语句类型上（类/`{:autocontracts}` 场景实测会不产出，见 `docs/fault-loc-results.md` §6）。

## 6. 调用约束（实测踩坑）

1. **工作目录隔离**：`check.dfy` 用 `Directory.GetCurrentDirectory()` 写入，并行调用必须每样例一个目录。
2. **文件名不能带空格**：数据集里有 26 个文件形如 `…_Dafny_from dafny main repo_…`，直接传参会被拆成多个参数并返回 1。做法是拷贝为 `p.dfy` 再运行，产物 `p.txt` 再改回原名。
3. **函数/引理不定位**：`FaultLocalization.cs:52-59` 的 switch 只处理 `Method`，其余类型只打印类型并跳过。

## 7. 最小调用示例

已在仓库内封装好，直接跑（无需任何绝对路径；上游位置由 `APR_WORKDIR` 或自动探测决定）：

```bat
scripts\run-faultloc.cmd verify --verification-time-limit 20 examples\listing-1.2-abs-bug.dfy
type results\faultloc\listing-1.2-abs-bug.txt      :: -> 10
```

等价的裸命令（`$AprRoot` 指上游仓库根，`$Work` 指任意空工作目录）：

```powershell
$AprRoot = $env:APR_WORKDIR                       # 或脚本自动探测得到的路径
$env:DOTNET_ROLL_FORWARD = 'LatestMajor'
$env:APR_REPAIR_OFF      = '1'
$env:APR_FAULTLOC_DIR    = Join-Path $Work 'faultloc'

Push-Location $Work
& (Join-Path $AprRoot 'dafny\Binaries\net6.0\Dafny.exe') verify --verification-time-limit 20 'p.dfy'
Pop-Location
Get-Content (Join-Path $Work 'faultloc\p.txt')    # -> 可疑行号，分号分隔
```

## 8. 与修复阶段的接口边界

> **注意：** `APR_REPAIR_OFF=1` 只跳过 LLM 修复，不会关闭故障定位。因此 `run-dafny.cmd` 不是完全不触发 APR 的纯验证入口；验证失败时仍可能生成 `check.dfy` 和可疑行文件。

本模块只负责"验证 + 定位"，不负责修：

- 需要修复时把 `APR_REPAIR_OFF` 去掉，此时会构造 `RepairGPT4o`（`APR.cs:42`），必须配置 OpenAI Key 或按 README 改成 LM Studio 本地模型（`Model/RepairLlama3.cs` 等）；
- 本模块的输出（可疑行列表）就是修复阶段的输入，不含任何模型调用，可单独复算。
