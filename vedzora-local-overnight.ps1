param(
  [Parameter(Mandatory=$true)][string]$Topics,
  [Parameter(Mandatory=$true)][string]$Config,
  [Parameter(Mandatory=$true)][string]$Out,
  [ValidateSet(8,10)][int]$Hours=8,
  [int]$PerVideoMinutes=20,
  [string]$Python="python"
)
$ErrorActionPreference="Stop"
$Topics = [System.IO.Path]::GetFullPath($Topics)
$Config = [System.IO.Path]::GetFullPath($Config)
$Out = [System.IO.Path]::GetFullPath($Out)
Push-Location $PSScriptRoot
try {
  & $Python -m vedzora_studio preflight --config $Config
  if ($LASTEXITCODE -ne 0) { throw "Local configuration did not pass." }
  & $Python -m vedzora_studio overnight --topics $Topics --config $Config --out $Out --hours $Hours --per-video-minutes $PerVideoMinutes --keep-awake
  if ($LASTEXITCODE -ne 0) { throw "Overnight queue stopped. Review morning-report and held jobs." }
} finally { Pop-Location }
