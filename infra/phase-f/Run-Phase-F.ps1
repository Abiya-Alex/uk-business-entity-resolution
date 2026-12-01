param(
    [ValidateSet('Local','Preflight','Deploy','Cleanup','Publish')][string]$Stage = 'Preflight',
    [string]$Repo = 'C:\AI\uk-business-resolution'
)
$ErrorActionPreference = 'Stop'
$env:Path += ';C:\Program Files\Amazon\AWSCLIV2'
$env:AWS_PROFILE = 'uk-business-resolution'
$env:AWS_REGION = 'eu-north-1'
$env:AWS_DEFAULT_REGION = 'eu-north-1'
$env:AWS_PAGER = ''
$Python = Join-Path $Repo '.venv\Scripts\python.exe'
if (-not (Test-Path $Python)) { throw 'Project virtual environment not found.' }
if ($Stage -eq 'Local') {
    & $Python (Join-Path $PSScriptRoot 'local_check.py') --repo $Repo
} elseif ($Stage -eq 'Publish') {
    & $Python (Join-Path $PSScriptRoot 'publish.py') --repo $Repo
} else {
    & $Python (Join-Path $PSScriptRoot 'phase_f.py') $Stage.ToLowerInvariant() --repo $Repo
}
if ($LASTEXITCODE -ne 0) { throw 'Phase F stopped. Read the error. If a deployment journal exists, run Cleanup.' }
