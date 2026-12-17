# Share TRACE-Tutor from this laptop through a free Cloudflare quick tunnel.
#   .\share_app.ps1         start (or restart) the app with a PIN + tunnel, print the link
#   .\share_app.ps1 -Stop   stop sharing (app and tunnel)
# The link only works while this laptop is on. It changes every time you run this.
param([switch]$Stop)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$logDir = Join-Path $env:TEMP "trace-tutor-share"
New-Item -ItemType Directory -Force $logDir | Out-Null
$cloudflared = "C:\Program Files (x86)\cloudflared\cloudflared.exe"
if (-not (Test-Path $cloudflared)) { $cloudflared = (Get-Command cloudflared).Source }

function Stop-Sharing {
    Get-Process cloudflared -ErrorAction SilentlyContinue | Stop-Process -Force
    Get-NetTCPConnection -LocalPort 8501 -State Listen -ErrorAction SilentlyContinue |
        ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }
}

if ($Stop) { Stop-Sharing; Write-Host "Sharing stopped." -ForegroundColor Yellow; exit 0 }

# PIN: kept in .share_pin (not committed) so it stays the same across restarts
$pinFile = Join-Path $PSScriptRoot ".share_pin"
if (-not (Test-Path $pinFile)) { (Get-Random -Minimum 100000 -Maximum 999999).ToString() | Set-Content $pinFile -NoNewline }
$pin = (Get-Content $pinFile -Raw).Trim()

Write-Host "Restarting TRACE-Tutor with PIN protection..." -ForegroundColor Cyan
Stop-Sharing
Start-Sleep 2
$env:TRACE_TUTOR_PIN = $pin
Start-Process python -ArgumentList "launch_app.py", "--server.headless=true" -WorkingDirectory $PSScriptRoot `
    -RedirectStandardOutput "$logDir\app.out.log" -RedirectStandardError "$logDir\app.err.log" -WindowStyle Hidden
Remove-Item Env:TRACE_TUTOR_PIN
$ok = $false
for ($i = 0; $i -lt 90; $i++) {
    try { if ((Invoke-WebRequest http://localhost:8501/_stcore/health -UseBasicParsing -TimeoutSec 2).Content -eq "ok") { $ok = $true; break } } catch {}
    Start-Sleep 2
}
if (-not $ok) { Write-Host "App did not start. See $logDir\app.err.log" -ForegroundColor Red; exit 1 }

Write-Host "Opening the tunnel..." -ForegroundColor Cyan
Remove-Item "$logDir\tunnel.log" -ErrorAction SilentlyContinue
Start-Process $cloudflared -ArgumentList "tunnel", "--no-autoupdate", "--url", "http://localhost:8501", "--logfile", "$logDir\tunnel.log" `
    -WindowStyle Hidden -RedirectStandardError "$logDir\tunnel.err.log" -RedirectStandardOutput "$logDir\tunnel.out.log"
$url = $null
for ($i = 0; $i -lt 60 -and -not $url; $i++) {
    Start-Sleep 2
    $text = (Get-Content "$logDir\tunnel.log", "$logDir\tunnel.err.log" -Raw -ErrorAction SilentlyContinue) -join "`n"
    if ($text -match "https://[a-z0-9-]+\.trycloudflare\.com") { $url = $Matches[0] }
}
if (-not $url) { Write-Host "Tunnel did not start. See $logDir\tunnel.err.log" -ForegroundColor Red; exit 1 }

"Link: $url`nPIN:  $pin`nStarted: $(Get-Date)" | Set-Content (Join-Path $PSScriptRoot "SHARE_LINK.txt")
Write-Host ""
Write-Host "  TRACE-Tutor is shared!" -ForegroundColor Green
Write-Host "  Link: $url" -ForegroundColor Green
Write-Host "  PIN:  $pin" -ForegroundColor Green
Write-Host "  (saved in SHARE_LINK.txt; keep this laptop on; stop with .\share_app.ps1 -Stop)"
