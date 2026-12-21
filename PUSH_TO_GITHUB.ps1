param(
  [Parameter(Mandatory = $true)]
  [string]$Token,
  [string]$Repo = ""
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

if (-not $Repo) {
  $existing = git remote get-url origin 2>$null
  if ($existing -and $existing -match 'github\.com[:/]([^/]+/[^/]+?)(?:\.git)?$') {
    $Repo = $Matches[1]
  }
}
$Repo = ($Repo -replace '\.git$', '')
if (-not $Repo) {
  throw "Pass -Repo 'owner/repo' (or configure git remote origin first)."
}

$cleanUrl = "https://github.com/$Repo.git"
$authUrl = "https://$Token@github.com/$Repo.git"

try {
  git remote remove origin 2>$null
  git remote add origin $authUrl
  git push -u origin main
  if ($LASTEXITCODE -ne 0) { throw "git push failed with exit code $LASTEXITCODE" }
  Write-Host "Push complete: $cleanUrl"
}
finally {
  # Never leave the token stored in .git/config
  git remote set-url origin $cleanUrl 2>$null
  $Token = $null
}
