param([string]$TargetDir="",[ValidateSet("","agents","codex","claude","cursor","dsh","antigravity","all")][string]$HostMode="",[string[]]$CleanupDir=@(),[switch]$Global,[switch]$Upgrade,[switch]$NoDoctor,[switch]$WithLayout,[switch]$WithScience,[switch]$WithExtras,[switch]$WithFonts,[switch]$WithAll)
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
if (Get-Command py -ErrorAction SilentlyContinue) {
  & py -3 -X utf8 @Flags
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
  & python -X utf8 @Flags
} elseif (Get-Command python3 -ErrorAction SilentlyContinue) {
  & python3 -X utf8 @Flags
} elseif (Get-Command uv -ErrorAction SilentlyContinue) {
  & uv run --no-project --python 3.12 @Flags
} else {
  Write-Error "请先安装 uv 或 Python 3.12 后重试。"
  exit 1
}
exit $LASTEXITCODE
