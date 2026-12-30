param([string]$OutCsv='', [string]$WorkDir='', [string]$AprWorkDir='')
$ErrorActionPreference='Stop'
. (Join-Path $PSScriptRoot 'lib\apr-paths.ps1')
$repoRoot=Split-Path -Parent $PSScriptRoot
if(-not $OutCsv){$OutCsv=Join-Path $repoRoot 'results\dataset\faultloc_repro.csv'}
if(-not $WorkDir){$WorkDir=Join-Path $repoRoot 'runs'}
$ds=Resolve-AprDatasetDir -WorkDir (Resolve-AprWorkDir -Explicit $AprWorkDir)
$table=@{}
foreach($r in Import-Csv -LiteralPath (Join-Path $ds 'Tables\fault_loc_table.csv')){$table[$r.Name]=$r}
$res=New-Object System.Collections.ArrayList
foreach($d in Get-ChildItem -LiteralPath $WorkDir -Directory){
 $meta=$table[$d.Name]; if(-not $meta){continue}
 $outDir=Join-Path $d.FullName 'out'
 $txt=Get-ChildItem -LiteralPath $outDir -File -ErrorAction SilentlyContinue | Where-Object {$_.Extension -eq '.txt'} | Select-Object -First 1
 $ck=Join-Path $d.FullName 'check.dfy'
 $lem=if(Test-Path -LiteralPath $ck){(Select-String -LiteralPath $ck -Pattern '^lemma check_' | Measure-Object).Count}else{0}
 $loc=@()
 if($txt){$raw=Get-Content -LiteralPath $txt.FullName -Raw;if($raw){$loc=@(($raw -split ';')|%{$_.Trim()}|?{$_ -match '^\d+$'}|%{[int]$_})}}
 $gt=if($meta.Line){[int][double]$meta.Line}else{-1}
 $auth=@([regex]::Matches([string]$meta.Fault_Loc,'\d+')|%{[int]$_.Value}|Sort-Object -Unique)
 $ours=@($loc|Sort-Object -Unique);$total=0;[void][double]::TryParse($meta.Total_Lines_Num,[ref]$total)
 [void]$res.Add([pscustomobject]@{
  Name=$d.Name;Type=$meta.Type;GtLine=$gt;LocLines=($loc -join ';');SuspCount=$loc.Count
  Hit=(($gt -gt 0)-and($loc -contains $gt));LemmaCount=$lem
  OurPercent=if($total -gt 0){[math]::Round($loc.Count/$total*100,2)}else{0}
  SetMatchAuthor=(($auth -join ',') -eq ($ours -join ','))
  AuthorSuspCount=$auth.Count;AuthorLoc=$meta.Fault_Loc;AuthorPercent=$meta.Fault_Loc_Percentage
  AuthorCategory=$meta.Category;ExitCode='';Secs='';HasOutput=[bool]$txt
 })
}
$res|Sort-Object Name|Export-Csv -LiteralPath $OutCsv -NoTypeInformation -Encoding utf8
$all=@($res);$valid=@($all|?{$_.GtLine -gt 0})
$h=@($valid|?{$_.Hit}).Count;$m=@($valid|?{$_.SetMatchAuthor}).Count
Write-Output "重建完成：$($all.Count) 条；有效真值：$($valid.Count)；无效记录：$($all.Count-$valid.Count)"
if($valid.Count){Write-Output ("Hit：$h/$($valid.Count) = "+[math]::Round($h/$valid.Count*100,1)+"%");Write-Output ("作者集合一致：$m/$($valid.Count) = "+[math]::Round($m/$valid.Count*100,1)+"%")}
Write-Output "历史目录无法可靠恢复进程退出码和真实耗时，ExitCode、Secs 留空。"
