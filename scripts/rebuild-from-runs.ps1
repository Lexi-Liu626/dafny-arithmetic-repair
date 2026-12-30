param(
  [string]$OutCsv = '',        # 默认 <仓库>/results/dataset/faultloc_repro.csv
  [string]$WorkDir = '',       # 默认 <仓库>/runs
  [string]$AprWorkDir = ''     # 上游仓库根；留空则读 $env:APR_WORKDIR 或自动探测
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'lib\apr-paths.ps1')
$repoRoot = Split-Path -Parent $PSScriptRoot
if (-not $OutCsv)  { $OutCsv  = Join-Path $repoRoot 'results\dataset\faultloc_repro.csv' }
if (-not $WorkDir) { $WorkDir = Join-Path $repoRoot 'runs' }
$ds   = Resolve-AprDatasetDir -WorkDir (Resolve-AprWorkDir -Explicit $AprWorkDir)
$work = $WorkDir
$table = @{}
foreach ($r in Import-Csv -LiteralPath (Join-Path $ds 'Tables\fault_loc_table.csv')) { $table[$r.Name] = $r }

$res = New-Object System.Collections.ArrayList
foreach ($d in Get-ChildItem -LiteralPath $work -Directory) {
  $meta = $table[$d.Name]
  if (-not $meta) { continue }
  $txt = Get-ChildItem -LiteralPath (Join-Path $d.FullName 'out') -File -ErrorAction SilentlyContinue | Select-Object -First 1
  $ck  = Join-Path $d.FullName 'check.dfy'
  $lem = if (Test-Path -LiteralPath $ck) { (Select-String -LiteralPath $ck -Pattern '^lemma check_' -AllMatches | Measure-Object).Count } else { 0 }
  $loc = @()
  if ($txt) {
    $raw = Get-Content -LiteralPath $txt.FullName -Raw
    if ($raw) { $loc = @(($raw -split ';') | ForEach-Object { $_.Trim() } | Where-Object { $_ -match '^\d+$' } | ForEach-Object { [int]$_ }) }
  }
  $secs = if ($txt) { [math]::Round(($txt.LastWriteTime - $d.CreationTime).TotalSeconds, 1) } else { -1 }
  $gt = if ($meta.Line) { [int][double]$meta.Line } else { -1 }
  $authNums = @([regex]::Matches([string]$meta.Fault_Loc, '\d+') | ForEach-Object { [int]$_.Value } | Sort-Object -Unique)
  $ourNums  = @($loc | Sort-Object -Unique)
  $tot = 0; [void][double]::TryParse($meta.Total_Lines_Num, [ref]$tot)
  [void]$res.Add([pscustomobject]@{
    Name = $d.Name; Type = $meta.Type; GtLine = $gt
    LocLines = ($loc -join ';'); SuspCount = $loc.Count; Hit = ($loc -contains $gt)
    LemmaCount = $lem
    OurPercent = if ($tot -gt 0) { [math]::Round($loc.Count / $tot * 100, 2) } else { 0 }
    SetMatchAuthor = (($authNums -join ',') -eq ($ourNums -join ','))
    AuthorSuspCount = $authNums.Count; AuthorLoc = $meta.Fault_Loc
    AuthorPercent = $meta.Fault_Loc_Percentage; AuthorCategory = $meta.Category
    ExitCode = 4; Secs = $secs; HasOutput = [bool]$txt
  })
}
$res | Sort-Object Name | Export-Csv -LiteralPath $OutCsv -NoTypeInformation -Encoding utf8
$n = @($res).Count
Write-Output ("重建完成: $n 条 -> $OutCsv")
Write-Output ("有输出: " + @($res | Where-Object HasOutput).Count + "，无输出: " + @($res | Where-Object { -not $_.HasOutput }).Count)
Write-Output ("Hit 率: " + [math]::Round((@($res | Where-Object Hit).Count / $n * 100), 1) + "%")
Write-Output ("与作者集合一致率: " + [math]::Round((@($res | Where-Object SetMatchAuthor).Count / $n * 100), 1) + "%")
