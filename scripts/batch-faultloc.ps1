param(
  [int]$Limit = 0,
  [string]$OutCsv = 'D:\c-dev\APRepair\results\faultloc_repro.csv',
  [int]$Throttle = 6,
  [string]$OnlyNames = ''
)
$ErrorActionPreference = 'Stop'
$ds   = 'D:\c-dev\APRepair\APRepair-of-Arithmetic-Programs-in-Dafny-using-LLMs-main\dataset\EvaluationDataset\hints_removed'
$code = Join-Path $ds 'All_Bugs_Code\Code'
$exe  = 'D:\c-dev\APRepair\APRepair-of-Arithmetic-Programs-in-Dafny-using-LLMs-main\dafny\Binaries\net6.0\Dafny.exe'
$work = 'D:\c-dev\APRepair\runs'
New-Item -ItemType Directory -Path $work -Force | Out-Null
New-Item -ItemType Directory -Path (Split-Path $OutCsv) -Force | Out-Null

$rows = Import-Csv -LiteralPath (Join-Path $ds 'Tables\fault_loc_table.csv')
$items = @(foreach ($r in $rows) {
  $file = Join-Path $code ($r.Name + '.dfy')
  if (-not (Test-Path -LiteralPath $file)) { continue }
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
Write-Host ("待处理: " + $items.Count + "  并行度: " + $Throttle)

$sw = [System.Diagnostics.Stopwatch]::StartNew()
$res = $items | ForEach-Object -Parallel {
  $it = $_
  $exe = $using:exe; $work = $using:work
  $t0 = [System.Diagnostics.Stopwatch]::StartNew()
  $d = Join-Path $work $it.Name
  New-Item -ItemType Directory -Path $d -Force | Out-Null
  New-Item -ItemType Directory -Path (Join-Path $d 'out') -Force | Out-Null
  Copy-Item -LiteralPath $it.File -Destination $d -Force
  Remove-Item -LiteralPath (Join-Path $d 'check.dfy') -Force -ErrorAction SilentlyContinue
  $outDir = Join-Path $d 'out'
  $childEnv = @{
    DOTNET_ROLL_FORWARD = 'LatestMajor'
    APR_REPAIR_OFF      = '1'
    APR_FAULTLOC_DIR    = $outDir
  }
  $p = Start-Process -FilePath $exe -ArgumentList @('verify', ($it.Name + '.dfy')) `
        -WorkingDirectory $d -Environment $childEnv -Wait -NoNewWindow -PassThru `
        -RedirectStandardOutput (Join-Path $d 'stdout.txt') -RedirectStandardError (Join-Path $d 'stderr.txt')
  $codeExit = $p.ExitCode
  $checkPath = Join-Path $d 'check.dfy'
  $lemmaCount = 0
  if (Test-Path -LiteralPath $checkPath) {
    $lemmaCount = (Select-String -LiteralPath $checkPath -Pattern '^lemma check_' -AllMatches | Measure-Object).Count
  }
  $outFile = Join-Path $d ('out\' + $it.Name + '.txt')
  $loc = @()
  if (Test-Path -LiteralPath $outFile) {
    $raw = Get-Content -LiteralPath $outFile -Raw
    if ($raw) { $loc = @(($raw -split ';') | ForEach-Object { $_.Trim() } | Where-Object { $_ -match '^\d+$' } | ForEach-Object { [int]$_ }) }
  }
  $t0.Stop()
  $hit = ($it.GtLine -ge 0) -and ($loc -contains $it.GtLine)
  $authNums = @([regex]::Matches([string]$it.AuthorLoc, '\d+') | ForEach-Object { [int]$_.Value } | Sort-Object -Unique)
  $ourNums  = @($loc | Sort-Object -Unique)
  $setMatch = (($authNums -join ',') -eq ($ourNums -join ','))
  $pct = if ($it.TotalLinesNum -and [double]$it.TotalLinesNum -gt 0) { [math]::Round($loc.Count / [double]$it.TotalLinesNum * 100, 2) } else { 0 }
  [pscustomobject]@{
    Name = $it.Name; Type = $it.Type; GtLine = $it.GtLine
    LocLines = ($loc -join ';'); SuspCount = $loc.Count; Hit = $hit
    LemmaCount = $lemmaCount; OurPercent = $pct; SetMatchAuthor = $setMatch
    AuthorSuspCount = $authNums.Count; AuthorLoc = $it.AuthorLoc
    AuthorPercent = $it.AuthorPercent; AuthorCategory = $it.AuthorCategory
    ExitCode = $codeExit; Secs = [math]::Round($t0.Elapsed.TotalSeconds, 1)
  }
} -ThrottleLimit $Throttle
$sw.Stop()
$res = @($res)
$res | Export-Csv -LiteralPath $OutCsv -NoTypeInformation -Encoding utf8
Write-Host ("完成: " + $res.Count + " 个，用时 " + [math]::Round($sw.Elapsed.TotalMinutes,1) + " 分钟")
Write-Host ("命中率(真值行在可疑集内): " + [math]::Round((@($res | Where-Object Hit).Count / $res.Count * 100), 1) + "%")
Write-Host ("与作者输出集合完全一致: " + [math]::Round((@($res | Where-Object SetMatchAuthor).Count / $res.Count * 100), 1) + "%")
