# One-line SHA-256 verified global installer for RecallForge (Windows PowerShell)
# Usage: irm https://raw.githubusercontent.com/Shuai-Lin2006/RecallForge/main/install-global.ps1 | iex
$ErrorActionPreference = "Stop"

$Repo = "Shuai-Lin2006/RecallForge"
$BaseUrl = "https://github.com/$Repo/releases/latest/download"
$TmpDir = Join-Path ([System.IO.Path]::GetTempPath()) ("recallforge-install-" + [System.Guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Path $TmpDir | Out-Null

try {
  Write-Host "正在获取 RecallForge 最新正式版校验清单..." -ForegroundColor Cyan
  $SumsPath = Join-Path $TmpDir "SHA256SUMS.txt"
  Invoke-WebRequest -Uri "$BaseUrl/SHA256SUMS.txt" -OutFile $SumsPath -UseBasicParsing

  $Line = Get-Content $SumsPath | Where-Object { $_ -match 'RecallForge-\d+\.\d+\.\d+\.zip$' } | Select-Object -First 1
  if (-not $Line) {
    throw "无法从 SHA256SUMS.txt 解析发布包文件名，请访问 https://github.com/$Repo/releases 手动下载。"
  }
  $Parts = ($Line.Trim() -split '\s+')
  $ExpectedSha = $Parts[0].ToLowerInvariant()
  $ZipName = $Parts[1]
  $ZipPath = Join-Path $TmpDir $ZipName

  Write-Host "正在下载 $ZipName..." -ForegroundColor Cyan
  Invoke-WebRequest -Uri "$BaseUrl/$ZipName" -OutFile $ZipPath -UseBasicParsing

  $ActualSha = (Get-FileHash -Path $ZipPath -Algorithm SHA256).Hash.ToLowerInvariant()
  if ($ActualSha -ne $ExpectedSha) {
    throw "SHA-256 校验失败：期望 $ExpectedSha，实际 $ActualSha。"
  }

  Write-Host "校验通过，正在解压并安装全局技能..." -ForegroundColor Cyan
  $SrcDir = Join-Path $TmpDir "src"
  Expand-Archive -Path $ZipPath -DestinationPath $SrcDir -Force
  & (Join-Path $SrcDir "RecallForge\install.ps1") -Global -Upgrade @args
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
  if (Test-Path $TmpDir) { Remove-Item -Recurse -Force $TmpDir -ErrorAction SilentlyContinue }
}
