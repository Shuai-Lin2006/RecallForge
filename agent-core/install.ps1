param([string]$TargetDir="",[ValidateSet("","agents","codex","claude","cursor","dsh","kimi","workbuddy","antigravity","all")][string]$HostMode="",[string[]]$CleanupDir=@(),[switch]$Global,[switch]$Upgrade,[switch]$NoDoctor,[switch]$WithLayout,[switch]$WithScience,[switch]$WithExtras,[switch]$WithFonts,[switch]$WithAll)
$ErrorActionPreference="Stop"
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
$env:PATH="$env:USERPROFILE\.local\bin;$env:USERPROFILE\.cargo\bin;$env:LOCALAPPDATA\Programs\uv;$env:PATH"
# Skip Windows Store placeholders and unsupported interpreter versions.
foreach ($Candidate in @("py", "python", "python3")) {
  $Bin = Get-Command $Candidate -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
  if (-not $Bin -or $Bin.Source -like "*\Microsoft\WindowsApps\*") { continue }
  $Versions = if ($Candidate -eq "py") { @("-3.12","-3") } else { @("default") }
  foreach ($Version in $Versions) {
    $Launch = @()
    if ($Version -ne "default") { $Launch += $Version }
    & $Bin.Source @Launch -I -c "import sys;sys.exit(not (3,11)<=sys.version_info[:2]<=(3,14))" 2>$null
    if ($LASTEXITCODE -eq 0) {
      & $Bin.Source @Launch -I -X utf8 @Flags
      exit $LASTEXITCODE
    }
  }
}
if (Get-Command uv -ErrorAction SilentlyContinue) {
  & uv run --no-project --python 3.12 python -I -X utf8 @Flags
  exit $LASTEXITCODE
}
throw "请先安装 uv 或 Python 3.12 后重试。"
