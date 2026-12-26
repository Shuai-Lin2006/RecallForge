# One-line SHA-256 verified global installer for RecallForge (Windows PowerShell)
# Usage: irm https://raw.githubusercontent.com/Shuai-Lin2006/RecallForge/main/install-global.ps1 | iex
& {
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
try {
  $Utf8NoBom = [System.Text.UTF8Encoding]::new($false)
  [Console]::InputEncoding = $Utf8NoBom
  [Console]::OutputEncoding = $Utf8NoBom
  $OutputEncoding = $Utf8NoBom
} catch {}
try { [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12 } catch {}

function Download-WithRetry {
  param([string]$Uri, [string]$OutFile, [int]$TimeoutSec = 30)
  for ($Attempt = 1; $Attempt -le 3; $Attempt++) {
    try {
      Invoke-WebRequest -Uri $Uri -OutFile $OutFile -UseBasicParsing -TimeoutSec $TimeoutSec
      return
    } catch {
      if ($Attempt -ge 3) { throw }
      Write-Host "下载遇到临时网络波动，第 $Attempt 次重试..." -ForegroundColor Yellow
      Start-Sleep -Seconds $Attempt
    }
  }
}

$Repo = "Shuai-Lin2006/RecallForge"
$BaseUrl = "https://github.com/$Repo/releases/latest/download"
$TmpDir = Join-Path ([System.IO.Path]::GetTempPath()) ("recallforge-install-" + [System.Guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Path $TmpDir | Out-Null

try {
  Write-Host "正在获取 RecallForge 最新正式版校验清单..." -ForegroundColor Cyan
  $SumsPath = Join-Path $TmpDir "SHA256SUMS.txt"
  Download-WithRetry -Uri "$BaseUrl/SHA256SUMS.txt" -OutFile $SumsPath -TimeoutSec 20

  $Line = Get-Content $SumsPath | Where-Object { $_ -match '^[a-f0-9]{64}\s+RecallForge-\d+\.\d+\.\d+\.zip$' } | Select-Object -First 1
  if (-not $Line) {
    throw "无法从 SHA256SUMS.txt 解析发布包文件名，请访问 https://github.com/$Repo/releases 手动下载。"
  }
  $Parts = ($Line.Trim() -split '\s+')
  $ExpectedSha = $Parts[0].ToLowerInvariant()
  $ZipName = $Parts[1]
  $ZipPath = Join-Path $TmpDir $ZipName

  # The remote manifest remains authoritative, even on cache hits.
  $CacheDir = Join-Path ([Environment]::GetFolderPath("LocalApplicationData")) "RecallForge"
  $Cache = Join-Path $CacheDir "installer.zip"
  $Hit = $false
  try {
    if (Test-Path -LiteralPath $Cache -PathType Leaf) {
      Copy-Item -LiteralPath $Cache -Destination $ZipPath
      $Hit = (Get-FileHash -LiteralPath $ZipPath -Algorithm SHA256).Hash -eq $ExpectedSha
    }
  } catch { $Hit = $false }

  if ($Hit) {
    Write-Host "已校验缓存中的 ${ZipName}，跳过重复下载。" -ForegroundColor Cyan
  } else {
    Write-Host "正在下载 $ZipName..." -ForegroundColor Cyan
    $Version = $ZipName -replace '^RecallForge-', '' -replace '\.zip$', ''
    Download-WithRetry -Uri "https://github.com/$Repo/releases/download/v$Version/$ZipName" -OutFile $ZipPath -TimeoutSec 45
    $ActualSha = (Get-FileHash -LiteralPath $ZipPath -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($ActualSha -ne $ExpectedSha) {
      throw "SHA-256 校验失败：期望 ${ExpectedSha}，实际 ${ActualSha}。"
    }
    try {
      New-Item -ItemType Directory -Force -Path $CacheDir | Out-Null
      $CacheTmp = Join-Path $CacheDir ([System.Guid]::NewGuid().ToString("N") + ".tmp")
      Copy-Item -LiteralPath $ZipPath -Destination $CacheTmp
      Move-Item -LiteralPath $CacheTmp -Destination $Cache -Force
    } catch { Write-Verbose "Cache unavailable" }
  }

  Write-Host "校验通过，正在解压并安装全局技能..." -ForegroundColor Cyan
  $SrcDir = Join-Path $TmpDir "src"
  try {
    Expand-Archive -Path $ZipPath -DestinationPath $SrcDir -Force
  } catch {
    Start-Sleep -Seconds 1
    Expand-Archive -Path $ZipPath -DestinationPath $SrcDir -Force
  }
  $InstallScript = Join-Path $SrcDir "RecallForge\install.ps1"
  $PsExe = (Get-Process -Id $PID).Path
  if (-not $PsExe) { $PsExe = "powershell.exe" }
  & $PsExe -NoProfile -ExecutionPolicy Bypass -File $InstallScript -Global -Upgrade @args
  if ($LASTEXITCODE -ne 0) { throw "RecallForge 安装失败 ($LASTEXITCODE)" }
} finally {
  if (Test-Path $TmpDir) { Remove-Item -Recurse -Force $TmpDir -ErrorAction SilentlyContinue }
}
} @args
