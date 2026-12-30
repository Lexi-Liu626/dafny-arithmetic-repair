param(
  [int]$TimeoutSec = 180,
  [int]$Throttle = 4,
  [string]$AprWorkDir = '',    # 上游仓库根；留空则读 $env:APR_WORKDIR 或自动探测
  [string]$WorkDir = '',       # 默认 <仓库>/runs
  [string]$Csv = ''            # 默认 <仓库>/results/dataset/faultloc_repro.csv
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'lib\apr-paths.ps1')
$repoRoot = Split-Path -Parent $PSScriptRoot
if (-not $WorkDir) { $WorkDir = Join-Path $repoRoot 'runs' }
if (-not $Csv)     { $Csv     = Join-Path $repoRoot 'results\dataset\faultloc_repro.csv' }
$apr  = Resolve-AprWorkDir -Explicit $AprWorkDir
$ds   = Resolve-AprDatasetDir -WorkDir $apr
$code = Join-Path $ds 'All_Bugs_Code\Code'
$exe  = Join-Path $apr 'dafny\Binaries\net6.0\Dafny.exe'
$work = $WorkDir

$rows = Import-Csv -LiteralPath $csv
$todo = @($rows | Where-Object { $_.HasOutput -ne 'True' })
Write-Output ("待重跑: " + $todo.Count + "  单样例超时: $TimeoutSec s  并行: $Throttle")
if ($todo.Count -eq 0) { return }

$todo | ForEach-Object -Parallel {
  $r = $_; $exe = $using:exe; $work = $using:work; $tmo = $using:TimeoutSec; $code = $using:code
  $d = Join-Path $work $r.Name
  New-Item -ItemType Directory -Path $d -Force | Out-Null
  Remove-Item -LiteralPath (Join-Path $d 'out') -Recurse -Force -ErrorAction SilentlyContinue
  New-Item -ItemType Directory -Path (Join-Path $d 'out') -Force | Out-Null
  Remove-Item -LiteralPath (Join-Path $d 'check.dfy') -Force -ErrorAction SilentlyContinue
  # 关键：拷成无空格文件名，规避参数被空格拆开的问题
  Copy-Item -LiteralPath (Join-Path $code ($r.Name + '.dfy')) -Destination (Join-Path $d 'p.dfy') -Force
  $childEnv = @{ DOTNET_ROLL_FORWARD='LatestMajor'; APR_REPAIR_OFF='1'; APR_FAULTLOC_DIR=(Join-Path $d 'out') }
  $p = Start-Process -FilePath $exe -ArgumentList @('verify', 'p.dfy') -WorkingDirectory $d `
        -Environment $childEnv -NoNewWindow -PassThru `
        -RedirectStandardOutput (Join-Path $d 'stdout.txt') -RedirectStandardError (Join-Path $d 'stderr.txt')
  $ok = $p.WaitForExit($tmo * 1000)
  $timedOut = $false
  if (-not $ok) { $timedOut = $true; try { $p.Kill($true) } catch {} }
  $srcTxt = Join-Path $d 'out\p.txt'
  if (Test-Path -LiteralPath $srcTxt) {
    Move-Item -LiteralPath $srcTxt -Destination (Join-Path $d ('out\' + $r.Name + '.txt')) -Force
  }
  [pscustomobject]@{ Name = $r.Name; TimedOut = $timedOut; ExitCode = if ($ok) { $p.ExitCode } else { -1 }
                     HasOut = (Test-Path -LiteralPath (Join-Path $d ('out\' + $r.Name + '.txt'))) }
} -ThrottleLimit $Throttle | ForEach-Object {
  Write-Output ("{0} | 超时={1} exit={2} 有输出={3}" -f $_.Name, $_.TimedOut, $_.ExitCode, $_.HasOut)
}
Write-Output '重跑结束，重新运行 rebuild-from-runs.ps1 合并结果'
