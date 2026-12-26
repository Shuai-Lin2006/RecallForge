param([string]$TargetDir="",[ValidateSet("","agents","codex","claude","cursor","dsh","kimi","workbuddy","antigravity","all")][string]$HostMode="",[string[]]$CleanupDir=@(),[switch]$Global,[switch]$Upgrade,[switch]$NoDoctor,[switch]$WithLayout,[switch]$WithScience,[switch]$WithExtras,[switch]$WithFonts,[switch]$WithAll)
$ErrorActionPreference="Stop"
try {
  $Utf8NoBom = [System.Text.UTF8Encoding]::new($false)
  [Console]::InputEncoding = $Utf8NoBom
  [Console]::OutputEncoding = $Utf8NoBom
  $OutputEncoding = $Utf8NoBom
} catch {}
$Flags=@((Join-Path $PSScriptRoot 'setup_skill.py'))
if ($Global) { $Flags+='--global' }
if ($TargetDir -ne "") { $Flags+=$TargetDir }
elseif (-not $Global) { $Flags+='.' }
if ($HostMode -ne "") { $Flags+=@('--host',$HostMode) }
foreach ($d in $CleanupDir) { if ($d -ne "") { $Flags+=@('--cleanup-dir',$d) } }
if ($WithLayout) { $Flags+='--with-layout' }
if ($WithScience) { $Flags+='--with-science' }
if ($WithExtras) { $Flags+='--with-extras' }
if ($WithFonts) { $Flags+='--with-fonts' }
if ($WithAll) { $Flags+='--with-all' }
if ($Upgrade) { $Flags+='--upgrade' }
if ($NoDoctor) { $Flags+='--no-doctor' }
$ExtraPy = @(
  "$env:LOCALAPPDATA\Programs\Python\Python312",
  "$env:LOCALAPPDATA\Programs\Python\Python313",
  "$env:LOCALAPPDATA\Programs\Python\Python314",
  "$env:LOCALAPPDATA\Programs\Python\Python311",
  "$env:USERPROFILE\miniconda3",
  "$env:USERPROFILE\anaconda3"
) -join ";"
$env:PATH="$env:USERPROFILE\.local\bin;$env:USERPROFILE\.cargo\bin;$env:LOCALAPPDATA\Programs\uv;$env:PATH;$ExtraPy"
# Skip Windows Store placeholders and unsupported interpreter versions.
$PrevEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"
foreach ($Candidate in @("py", "python", "python3")) {
  $Bins = @(Get-Command $Candidate -All -CommandType Application -ErrorAction SilentlyContinue | Where-Object { $_.Source -and $_.Source -notlike "*\Microsoft\WindowsApps\*" })
  foreach ($Bin in $Bins) {
    $Versions = if ($Candidate -eq "py") { @("-3.12","-3.13","-3.14","-3.11","-3") } else { @("default") }
    foreach ($Version in $Versions) {
      $Launch = @()
      if ($Version -ne "default") { $Launch += $Version }
      $global:LASTEXITCODE = 1
      & $Bin.Source @Launch -I -c "import sys;sys.exit(not (3,11)<=sys.version_info[:2]<=(3,14))" 2>$null
      if ($LASTEXITCODE -eq 0) {
        $ErrorActionPreference = $PrevEap
        & $Bin.Source @Launch -I -X utf8 @Flags
        exit $LASTEXITCODE
      }
    }
  }
}
$ErrorActionPreference = $PrevEap
if (Get-Command uv -ErrorAction SilentlyContinue) {
  & uv run --no-project --python 3.12 python -I -X utf8 @Flags
  exit $LASTEXITCODE
}
throw "请先安装 uv 或 Python 3.12 后重试。"
