# 一键准备 Dafny 复现环境：放置 Z3 → 绕过 Gradle → 还原 → 编译
# 用法： powershell -File setup-dafny.ps1 -WorkDir "D:\path\to\APRepair-of-...-main"
param(
  [Parameter(Mandatory = $true)][string]$WorkDir,
  [string]$Z3Url = 'https://github.com/dafny-lang/solver-builds/releases/download/snapshot-2023-08-02/z3-4.12.1-x64-windows-2019-bin.zip'
)

$ErrorActionPreference = 'Stop'
$dafny = Join-Path $WorkDir 'dafny'
$bin = Join-Path $dafny 'Binaries'
if (-not (Test-Path $dafny)) { throw "找不到 $dafny，请把 -WorkDir 指向上游仓库根目录" }

# 1. 下载并放置 Z3（Dafny 按 Binaries/z3/bin/z3-4.12.1.exe 查找求解器）
$zb = Join-Path $bin 'z3\bin'
New-Item -ItemType Directory -Path $zb -Force | Out-Null
$z3exe = Join-Path $zb 'z3-4.12.1.exe'
if (-not (Test-Path $z3exe)) {
  $tmp = Join-Path $WorkDir '_z3dl'
  New-Item -ItemType Directory -Path $tmp -Force | Out-Null
  $zip = Join-Path $tmp 'z3.zip'
  Write-Host "下载 Z3 4.12.1 ..."
  curl.exe -L --retry 3 -o $zip $Z3Url
  Expand-Archive -LiteralPath $zip -DestinationPath $tmp -Force
  $src = Get-ChildItem -LiteralPath $tmp -Filter 'z3-4.12.1.exe' -Recurse | Select-Object -First 1
  if (-not $src) { throw 'Z3 压缩包内未找到 z3-4.12.1.exe' }
  Copy-Item -LiteralPath $src.FullName -Destination $z3exe -Force
  Copy-Item -LiteralPath $z3exe -Destination (Join-Path $zb 'z3.exe') -Force
  Remove-Item -LiteralPath $tmp -Recurse -Force
}
# Release 输出在 Binaries/net6.0/，运行时也在此目录查找 z3
$zb2 = Join-Path $bin 'net6.0\z3\bin'
New-Item -ItemType Directory -Path $zb2 -Force | Out-Null
Copy-Item -LiteralPath $z3exe -Destination (Join-Path $zb2 'z3-4.12.1.exe') -Force -ErrorAction SilentlyContinue
Copy-Item -LiteralPath $z3exe -Destination (Join-Path $zb2 'z3.exe') -Force -ErrorAction SilentlyContinue

# 2. 占位 jar，跳过需要联网 Gradle 的 Java 运行时打包（仅影响「编译成 Java」）
$jar = Join-Path $dafny 'Source\DafnyRuntime\DafnyRuntimeJava\build\libs\DafnyRuntime-4.4.0.jar'
if (-not (Test-Path $jar)) {
  New-Item -ItemType Directory -Path (Split-Path $jar) -Force | Out-Null
  $stub = Join-Path $env:TEMP ('jarstub_' + [guid]::NewGuid().ToString('N'))
  New-Item -ItemType Directory -Path "$stub\META-INF" -Force | Out-Null
  Set-Content -LiteralPath "$stub\META-INF\MANIFEST.MF" -Value "Manifest-Version: 1.0`r`nCreated-By: local-stub`r`n" -NoNewline
  Add-Type -AssemblyName System.IO.Compression.FileSystem
  [System.IO.Compression.ZipFile]::CreateFromDirectory($stub, "$stub.zip")
  Move-Item -LiteralPath "$stub.zip" -Destination $jar -Force
  Remove-Item -LiteralPath $stub -Recurse -Force
}

# 3. 还原 + 编译（缓存与 CLI 目录全部指向工作盘，避免写入 C 盘）
$env:NUGET_PACKAGES = Join-Path $WorkDir '_nuget'
$env:DOTNET_CLI_HOME = Join-Path $WorkDir '_dotnethome'
$env:DOTNET_ROLL_FORWARD = 'LatestMajor'   # 关键：coco 等 net6.0 工具在本机只有 8.0 运行时
$env:DOTNET_CLI_TELEMETRY_OPTOUT = '1'

Push-Location $dafny
try {
  dotnet restore Source\Dafny\Dafny.csproj
  dotnet build Source\Dafny\Dafny.csproj -c Release --nologo
} finally { Pop-Location }

$exe = Join-Path $bin 'net6.0\Dafny.exe'
if (Test-Path $exe) { Write-Host "完成：$exe" -ForegroundColor Green } else { throw '编译未产出 Dafny.exe，请检查构建日志' }
