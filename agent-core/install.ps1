param([string]$TargetDir=".",[ValidateSet("agents","claude","cursor","dsh","all")][string]$HostMode="agents",[switch]$Upgrade,[switch]$NoDoctor,[switch]$WithLayout,[switch]$WithScience,[switch]$WithExtras,[switch]$WithFonts,[switch]$WithAll)
$ErrorActionPreference="Stop"
$Flags=@((Join-Path $PSScriptRoot 'setup_skill.py'),$TargetDir,'--host',$HostMode)
if ($WithLayout) { $Flags+='--with-layout' }
if ($WithScience) { $Flags+='--with-science' }
if ($WithExtras) { $Flags+='--with-extras' }
if ($WithFonts) { $Flags+='--with-fonts' }
if ($WithAll) { $Flags+='--with-all' }
if ($Upgrade) { $Flags+='--upgrade' }
if ($NoDoctor) { $Flags+='--no-doctor' }
if (Get-Command uv -ErrorAction SilentlyContinue) {
  & uv run --no-project --no-config --python 3.12 @Flags
} else {
  & python -X utf8 @Flags
}
exit $LASTEXITCODE
