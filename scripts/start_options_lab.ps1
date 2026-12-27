<#
.SYNOPSIS
Zero-secret PowerShell launcher for Options Lab with read-only IBKR Flex sync (Level 2A).

Supports either masked SecureString prompt (use Right-Click or Shift+Insert to paste in VS Code
PowerShell 5.1) or `-FromClipboard` (reads token from clipboard, validates, and clears clipboard
immediately). Token is never echoed, never saved to history/disk, and wiped on exit.
#>
param(
    [string]$QueryId = $env:IBKR_FLEX_QUERY_ID,
    [switch]$FromClipboard
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

while (-not $QueryId -or ($QueryId.Trim() -notmatch '^[0-9]{1,20}$')) {
    if ($QueryId) {
        Write-Warning "IBKR Flex Query ID must be numeric (digits only)."
    }
    $QueryId = Read-Host "IBKR Flex Query ID"
}

$token = ""
$sec = $null
if ($FromClipboard) {
    $rawClip = Get-Clipboard -Raw -ErrorAction SilentlyContinue
    $token = if ($null -ne $rawClip) { $rawClip.Trim() } else { "" }
    Set-Clipboard -Value "" -ErrorAction SilentlyContinue
    if ($token -notmatch '^[A-Za-z0-9_-]{10,128}$') {
        Write-Error "Clipboard did not contain a valid IBKR Flex Token (got $($token.Length) chars). Copy token first, then re-run with -FromClipboard."
        exit 1
    }
    Write-Host "IBKR Flex Token loaded from clipboard ($($token.Length) chars; clipboard cleared)." -ForegroundColor Green
}
else {
    while ($token -notmatch '^[A-Za-z0-9_-]{10,128}$') {
        if ($sec) { $sec.Dispose(); $sec = $null }
        $sec = Read-Host "IBKR Flex Token (hidden - use Right-Click or Shift+Insert to paste)" -AsSecureString
        $token = [Net.NetworkCredential]::new("", $sec).Password.Trim()
        if ($token -notmatch '^[A-Za-z0-9_-]{10,128}$') {
            Write-Warning "Token was empty or invalid (got $($token.Length) chars). Tip: in VS Code PowerShell 5.1, Ctrl+V may not paste into hidden prompts - use Right-Click, Shift+Insert, or run with -FromClipboard."
        }
    }
    Write-Host "IBKR Flex Token captured ($($token.Length) chars, masked)." -ForegroundColor Green
}

$env:IBKR_FLEX_TOKEN = $token
$env:IBKR_FLEX_QUERY_ID = $QueryId.Trim()
$token = ""

try {
    python run.py app
}
finally {
    Remove-Item Env:IBKR_FLEX_TOKEN -ErrorAction SilentlyContinue
    if ($sec) { $sec.Dispose() }
}
