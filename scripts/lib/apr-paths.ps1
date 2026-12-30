# 上游仓库路径解析（供其他脚本 dot-source）
# 优先级：显式参数 > 环境变量 APR_WORKDIR > 相对本脚本自动探测
$script:AprUpstreamName = 'APRepair-of-Arithmetic-Programs-in-Dafny-using-LLMs-main'

function Resolve-AprWorkDir {
  param([string]$Explicit)

  $repoRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)   # scripts/lib -> scripts -> 仓库根
  $cands = New-Object System.Collections.ArrayList
  if ($Explicit) { [void]$cands.Add($Explicit) }
  if ($env:APR_WORKDIR) { [void]$cands.Add($env:APR_WORKDIR) }
  # 兼容几种常见克隆位置
  foreach ($rel in @('', 'upstream', '..', '..\..')) {
    $base = if ($rel) { Join-Path $repoRoot $rel } else { $repoRoot }
    [void]$cands.Add((Join-Path $base $script:AprUpstreamName))
  }
  [void]$cands.Add($repoRoot)   # 已把上游内容直接放在仓库根（dafny/ 在根下）

  foreach ($c in $cands) {
    if (-not $c) { continue }
    $exe = Join-Path $c 'dafny\Binaries\net6.0\Dafny.exe'
    if (Test-Path -LiteralPath $exe) { return (Resolve-Path -LiteralPath $c).Path }
  }
  throw @"
找不到上游仓库（APRepair-of-Arithmetic-Programs-in-Dafny-using-LLMs-main，需含 dafny\Binaries\net6.0\Dafny.exe）。
请任选其一：
  1) 设置环境变量：  `$env:APR_WORKDIR = '<上游仓库根目录>'
  2) 把上游仓库克隆到本仓库根下的 upstream\ 目录
  3) 把上游仓库与本仓库放在同一父目录
已尝试的位置：$($cands -join '; ')
"@
}

function Resolve-AprDatasetDir {
  param([string]$WorkDir)
  return (Join-Path $WorkDir 'dataset\EvaluationDataset\hints_removed')
}
