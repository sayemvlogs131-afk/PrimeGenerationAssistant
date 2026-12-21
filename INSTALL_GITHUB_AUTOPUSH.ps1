param(
  [string]$Token = "",
  [string]$Repo = ""
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

if (!(Test-Path (Join-Path $root ".git"))) {
  throw "This folder is not a Git repository."
}

# Resolve owner/repo from the existing origin if not provided explicitly.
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
$owner = ($Repo -split '/')[0]
$remoteUrl = "https://github.com/$Repo.git"

# 1) Install post-commit hook: every commit is pushed automatically.
$hookDir = Join-Path $root ".git\hooks"
if (!(Test-Path $hookDir)) { New-Item -ItemType Directory -Path $hookDir -Force | Out-Null }
$hook = @'
#!/bin/sh
git push origin main >/dev/null 2>&1 || echo "[git] Auto-push failed. Run PUSH_NOW.bat to retry."
exit 0
'@
Set-Content -Path (Join-Path $hookDir "post-commit") -Value $hook -Encoding ASCII

# 2) Make sure the remote is clean (never store a token in .git/config).
git remote remove origin 2>$null
git remote add origin $remoteUrl

# 3) Store credentials in Windows Credential Manager only if a token was supplied.
if ($Token -ne "") {
  $cred = "protocol=https`nhost=github.com`nusername=$owner`npassword=$Token`n`n"
  $cred | git credential approve
  $Token = $null
}

Write-Host "GitHub auto-push installed."
Write-Host "Remote: $remoteUrl"
Write-Host "Every 'git commit' will now push to main automatically."
