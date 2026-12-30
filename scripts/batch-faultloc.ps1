param(
  [int]$Limit = 0,
  [string]$OutCsv = '',        # 默认 <仓库>/results/dataset/faultloc_repro.csv
  [int]$Throttle = 6,
  [int]$TimeLimit = 0,
  [int]$TimeoutSec = 900,
  [string]$WorkDir = '',       # 默认 <仓库>/runs
  [string]$NameList = '',
  [string]$OnlyNames = '',
  [string]$AprWorkDir = ''     # 上游仓库根；留空则读 $env:APR_WORKDIR 或自动探测
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'lib\apr-paths.ps1')
$repoRoot = Split-Path -Parent $PSScriptRoot
if (-not $OutCsv)  { $OutCsv  = Join-Path $repoRoot 'results\dataset\faultloc_repro.csv' }
if (-not $WorkDir) { $WorkDir = Join-Path $repoRoot 'runs' }
$apr  = Resolve-AprWorkDir -Explicit $AprWorkDir
$ds   = Resolve-AprDatasetDir -WorkDir $apr
$code = Join-Path $ds 'All_Bugs_Code\Code'
$exe  = Join-Path $apr 'dafny\Binaries\net6.0\Dafny.exe'
New-Item -ItemType Directory -Path $WorkDir -Force | Out-Null
New-Item -ItemType Directory -Path (Split-Path $OutCsv) -Force | Out-Null

$rows = Import-Csv -LiteralPath (Join-Path $ds 'Tables\fault_loc_table.csv')
$want = if ($NameList -and (Test-Path -LiteralPath $NameList)) { @(Get-Content -LiteralPath $NameList | Where-Object { $_.Trim() } | ForEach-Object { $_.Trim() }) } else { $null }
$items = @(foreach ($r in $rows) {
  $file = Join-Path $code ($r.Name + '.dfy')
  if (-not (Test-Path -LiteralPath $file)) { continue }
  if ($want -and ($want -notcontains $r.Name)) { continue }
  if ($OnlyNames -and ($r.Name -notmatch $OnlyNames)) { continue }
  [pscustomobject]@{
    Name = $r.Name; File = $file
    GtLine = if ($r.Line) { [int][double]$r.Line } else { -1 }
    AuthorLoc = $r.Fault_Loc
    AuthorPercent = $r.Fault_Loc_Percentage
    AuthorCategory = $r.Category
    Type = $r.Type
    TotalLinesNum = $r.Total_Lines_Num
  }
})
if ($Limit -gt 0) { $items = @($items | Select-Object -First $Limit) }
Write-Host ("待处理: {0}  并行: {1}  时间上限: {2}" -f $items.Count, $Throttle, $(if ($TimeLimit -gt 0) { "$TimeLimit s" } else { '默认' }))

$res = $items | ForEach-Object -Parallel {
  $it = $_; $exe = $using:exe; $work = $using:WorkDir; $t = $using:TimeLimit; $tmo = $using:TimeoutSec
  $t0 = [System.Diagnostics.Stopwatch]::StartNew()
  $d = Join-Path $work $it.Name
  New-Item -ItemType Directory -Path $d -Force | Out-Null
  Remove-Item -LiteralPath (Join-Path $d 'out') -Recurse -Force -ErrorAction SilentlyContinue
  New-Item -ItemType Directory -Path (Join-Path $d 'out') -Force | Out-Null
  Remove-Item -LiteralPath (Join-Path $d 'check.dfy') -Force -ErrorAction SilentlyContinue
  # 拷成无空格文件名，规避文件名空格被当成多个参数
  Copy-Item -LiteralPath $it.File -Destination (Join-Path $d 'p.dfy') -Force
  $childEnv = @{ DOTNET_ROLL_FORWARD='LatestMajor'; APR_REPAIR_OFF='1'; APR_FAULTLOC_DIR=(Join-Path $d 'out') }
  $dargs = @('verify')
  if ($t -gt 0) { $dargs += @('--verification-time-limit', "$t") }
  $dargs += 'p.dfy'
  $p = Start-Process -FilePath $exe -ArgumentList $dargs -WorkingDirectory $d -Environment $childEnv `
        -NoNewWindow -PassThru -RedirectStandardOutput (Join-Path $d 'stdout.txt') -RedirectStandardError (Join-Path $d 'stderr.txt')
  $ok = $p.WaitForExit($tmo * 1000)
  $timedOut = $false
  if (-not $ok) { $timedOut = $true; try { $p.Kill($true) } catch {} }
  $srcTxt = Join-Path $d 'out\p.txt'
  if (Test-Path -LiteralPath $srcTxt) { Move-Item -LiteralPath $srcTxt -Destination (Join-Path $d ('out\' + $it.Name + '.txt')) -Force }
  $checkPath = Join-Path $d 'check.dfy'
  $lemmaCount = if (Test-Path -LiteralPath $checkPath) { (Select-String -LiteralPath $checkPath -Pattern '^lemma check_' -AllMatches | Measure-Object).Count } else { 0 }
  $loc = @()
  $outFile = Join-Path $d ('out\' + $it.Name + '.txt')
  if (Test-Path -LiteralPath $outFile) {
    $raw = Get-Content -LiteralPath $outFile -Raw
    if ($raw) { $loc = @(($raw -split ';') | ForEach-Object { $_.Trim() } | Where-Object { $_ -match '^\d+$' } | ForEach-Object { [int]$_ }) }
  }
  $t0.Stop()
  $hit = ($it.GtLine -ge 0) -and ($loc -contains $it.GtLine)
  $authNums = @([regex]::Matches([string]$it.AuthorLoc, '\d+') | ForEach-Object { [int]$_.Value } | Sort-Object -Unique)
  $ourNums  = @($loc | Sort-Object -Unique)
  $tot = 0; [void][double]::TryParse($it.TotalLinesNum, [ref]$tot)
  [pscustomobject]@{
    Name = $it.Name; Type = $it.Type; GtLine = $it.GtLine
    LocLines = ($loc -join ';'); SuspCount = $loc.Count; Hit = $hit
    LemmaCount = $lemmaCount
    OurPercent = if ($tot -gt 0) { [math]::Round($loc.Count / $tot * 100, 2) } else { 0 }
    SetMatchAuthor = (($authNums -join ',') -eq ($ourNums -join ','))
    AuthorSuspCount = $authNums.Count; AuthorLoc = $it.AuthorLoc
    AuthorPercent = $it.AuthorPercent; AuthorCategory = $it.AuthorCategory
    ExitCode = if ($ok) { $p.ExitCode } else { -1 }
    TimedOut = $timedOut
    HasOutput = (Test-Path -LiteralPath $outFile)
    Secs = [math]::Round($t0.Elapsed.TotalSeconds, 1)
  }
} -ThrottleLimit $Throttle

$res = @($res)
$res | Export-Csv -LiteralPath $OutCsv -NoTypeInformation -Encoding utf8
$n = $res.Count
Write-Host ("完成: $n 个 -> $OutCsv")
Write-Host ("有输出: " + @($res | Where-Object HasOutput).Count + "，超时: " + @($res | Where-Object TimedOut).Count)
Write-Host ("Hit 率: " + [math]::Round((@($res | Where-Object Hit).Count / $n * 100), 1) + "%")
Write-Host ("与作者集合一致率: " + [math]::Round((@($res | Where-Object SetMatchAuthor).Count / $n * 100), 1) + "%")
