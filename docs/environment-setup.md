# 环境搭建记录：Dafny 4.4.0 + Z3 4.12.1（Windows）

> 对应 `docs/reproduction-plan.md` 的 Stage 0 / Stage 1：环境准备与最小验证基线。
> 记录日期：2026-12-30。全部依赖与产物位于 D 盘。

## 1. 版本清单

| 组件 | 版本 | 说明 |
|---|---|---|
| Dafny | 4.4.0 | 由作者公开实现仓库的源码编译（`Source/` 下 C# 工程） |
| 求解器 Z3 | 4.12.1 (x64) | 必须是该版本；文件名须为 `z3-4.12.1.exe` |
| Boogie | 3.0.11 | 通过 NuGet `Boogie.ExecutionEngine` 获取 |
| .NET SDK | 8.0.408 | 编译目标框架 net6.0 |
| .NET 运行时 | Microsoft.NETCore.App 8.0.15 | 无 6.0 运行时，靠 `DOTNET_ROLL_FORWARD=LatestMajor` 运行 |
| 操作系统 | Windows 11 | 构建与运行环境 |
| Python | 3.13.16 | 本阶段未使用（后续 notebook 阶段再处理） |

## 2. 目录约定

**仓库内不含任何绝对路径**：所有脚本通过 `APR_WORKDIR` 环境变量或自动探测定位上游仓库，支持以下任意布局（按优先级）：

1. `APR_WORKDIR` 指向上游根目录（显式覆盖，推荐 CI / 多机使用）；
2. 上游克隆在本仓库的 `upstream\APRepair-of-Arithmetic-Programs-in-Dafny-using-LLMs-main\`（`.gitignore` 已排除）；
3. 上游与本仓库同级（`<父目录>\APRepair-of-...-main\`）；
4. 上游在上级的上级（仓库位于 `<父目录>\repo\dafny-arithmetic-repair\` 这类两层结构时）；
5. 已把上游内容直接放在本仓库根（根下有 `dafny\`、`dataset\`）。

| 用途 | 路径（示例，实际以你的克隆位置为准） |
|---|---|
| 作者原始实现（上游，不入库） | `<APR_WORKDIR>`（如 `<盘符>:\path\to\APRepair-of-Arithmetic-Programs-in-Dafny-using-LLMs-main\`） |
| 本仓库工作副本 | 任意克隆位置；下文以 `<repo>` 指代 |
| Z3 与构建缓存 | 上游目录内 `dafny\Binaries\`、`_nuget\`、`_dotnethome\` |

## 3. 搭建步骤

### 3.1 放置 Z3

Dafny 在可执行文件同级目录按固定文件名查找求解器（`DafnyOptions.cs:1131-1141`，Windows 下为
`z3\bin\z3-4.12.1.exe`）。由于 Release 输出位于 `Binaries\net6.0\`，需要放两处：

```
dafny\Binaries\z3\bin\z3-4.12.1.exe              （及 z3.exe 别名）
dafny\Binaries\net6.0\z3\bin\z3-4.12.1.exe
```

官方可用的 Z3 构建（与作者 CI 同源）：

```
https://github.com/dafny-lang/solver-builds/releases/download/snapshot-2023-08-02/z3-4.12.1-x64-windows-2019-bin.zip
```

解压后仅一个 `z3-4.12.1.exe`。校验：`z3.exe --version` → `Z3 version 4.12.1 - 64 bit`。

### 3.2 应用本地适配补丁

上游代码有三处导致验证失败即崩溃或结果不落盘，需打补丁（见 `patches/0001-apr-local-adapter.patch`，第 5 节说明）：

```bash
cd <上游目录>
git apply <本仓库>/patches/0001-apr-local-adapter.patch
```

### 3.3 编译

自动化（推荐）：

```powershell
# 方式一：显式指定上游根目录
powershell -File scripts\setup-dafny.ps1 -WorkDir "<盘符>:\path\to\APRepair-of-...-main"

# 方式二：先设环境变量，后续所有脚本都可省略参数
$env:APR_WORKDIR = "<盘符>:\path\to\APRepair-of-...-main"
```

手工等价步骤（`$WorkDir` 为上游根目录）：

```powershell
$env:NUGET_PACKAGES="$WorkDir\_nuget"
$env:DOTNET_CLI_HOME="$WorkDir\_dotnethome"
$env:DOTNET_ROLL_FORWARD='LatestMajor'
cd <上游目录>\dafny
dotnet restore Source\Dafny\Dafny.csproj
dotnet build   Source\Dafny\Dafny.csproj -c Release
```

产物：`dafny\Binaries\net6.0\Dafny.exe`。

## 4. 构建过程中遇到的四个问题

| # | 现象 | 原因 | 处置 |
|---|---|---|---|
| 1 | `dotnet tool run coco` 报 `You must install or update .NET to run this application … 6.0.0` | 语法解析器生成器 `coco` 是 net6.0 工具，本机只有 8.0 运行时 | 构建前设 `DOTNET_ROLL_FORWARD=LatestMajor` |
| 2 | 构建中断于 `Downloading gradle-8.4-rc-3-bin.zip failed: timeout` | `DafnyRuntime` 项目用 Gradle 打包 Java 运行时，分发站不可达 | 预置占位文件 `Source\DafnyRuntime\DafnyRuntimeJava\build\libs\DafnyRuntime-4.4.0.jar`，MSBuild 依据 Inputs/Outputs 跳过 Gradle。仅影响「编译到 Java」，不影响验证 |
| 3 | 已放 Z3 仍报找不到求解器 | Release 输出在 `Binaries\net6.0\`；求解器文件名必须带版本号 | 按 3.1 放两处、用 `z3-4.12.1.exe` |
| 4 | 程序验证失败后进程抛出 `OpenAI API key is not set in the environment variables` 并退出 | `APR.cs:42` 无条件构造 `RepairGPT4o`，验证一失败就进入 LLM 修复流程 | 使用补丁中的 `APR_REPAIR_OFF=1`，跳过 LLM 只跑验证与定位 |

## 5. 本地适配补丁内容

| 文件 | 位置 | 改动 | 原因 |
|---|---|---|---|
| `Source/DafnyDriver/APR/APR.cs` | 构造函数 | `Repair` 仅在 `APR_REPAIR_OFF != "1"` 时构造 | 无 API Key 时避免崩溃 |
| 同上 | `ExecuteFaultLocalization()` | `Repair?.UpdateSusp_Stmt(...)` | 空安全 |
| 同上 | `ExecuteRepair()` | `Repair?.Repair()` | 空安全 |
| `Source/DafnyDriver/APR/FaultLocalization.cs` | `folderPath` 字段 | 改为读取 `APR_FAULTLOC_DIR`，默认 `…\faultloc` | 原值为占位路径 `@\"Path\To\Fault_Loc_List\"`，不可用 |
| 同上 | `VerifyProgram()` | 取消注释 `WriteFaultLocalization()` | 原代码把结果输出注释掉了，可疑行不落盘 |

**改动不涉及算法**：Hoare 状态计算、蕴含式生成、可疑语句判定逻辑保持原样。回滚方式：

```bash
git apply -R patches/0001-apr-local-adapter.patch   # 然后重新编译
```

构建绕过用的占位 jar 不属源码改动。

## 6. 运行方式与验收结果

```powershell
# 普通验证
scripts\run-dafny.cmd    verify examples\listing-1.1-example.dfy

# 只跑验证 + 故障定位（内置 APR_REPAIR_OFF，输出到 results\faultloc）
scripts\run-faultloc.cmd verify examples\listing-1.2-abs-bug.dfy
```

| 样例 | 命令 | 实测结果 |
|---|---|---|
| `examples/listing-1.1-example.dfy` | `run-dafny.cmd verify` | `1 verified, 0 errors`，退出码 0 |
| `examples/abs-ok.dfy` | `run-faultloc.cmd verify` | `1 verified, 0 errors`，不产生定位输出（无误报） |
| `examples/listing-1.2-abs-bug.dfy` | `run-faultloc.cmd verify` | 报告第 10 行后置条件失败；`results/faultloc/abs-bug-suspicious-lines.txt` = `10`，与人工判断一致 |

`results/faultloc/abs-bug-check-lemmas.dfy` 是故障定位的中间产物，说明「状态条件 → 蕴含式 → 可验证 lemma」的对应关系：

```dafny
lemma check_1(x:int,res:int)
  requires !(x >= 0)
  requires res == x * 1
  ensures x >= 0 ==> res == x
  ensures x < 0 ==> res == -x
{ }
```

该 lemma 验证失败 → 对应语句（第 10 行 `return x * 1;`）被标记为可疑。

## 7. 与环境相关的已知限制

1. 故障定位只处理 `Method`；`Function` 与循环体内部语句在 `FaultLocalization.cs:52-59` 被跳过。
2. `check.dfy` 写入**当前工作目录**（`VerifyProgram.cs:200-204`），批量运行必须串行，否则互相覆盖。
3. 蕴含式编号依赖名称解析（`VerifyProgram.cs:105` 的 `Split('_')[1]`、`:115` 的 `Contains`），蕴含式 ≥ 11 个时存在 `check_1` / `check_11` 混淆风险。
4. 占位 jar 使「把 Dafny 编译成 Java」不可用；纯验证不受影响。如需该功能，需能联网获取 Gradle 或改用官方预编译发布包。
5. 本机无 .NET 6 运行时，所有运行依赖 `DOTNET_ROLL_FORWARD=LatestMajor`；若安装 .NET 6 运行时（会写入系统盘）可去掉该依赖。
