@echo off
title VPP Sim Platform
cd /d "D:\DSHSYBA\vpp_sim"
echo Checking if platform is running...
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -Command "$up = [bool](Get-NetTCPConnection -LocalPort 8501 -State Listen -ErrorAction SilentlyContinue); if (-not $up) { Write-Host 'Starting Streamlit (cold start may take 10-30s)...'; Start-Process -WindowStyle Minimized -FilePath 'D:\DSHSYBA\vpp_sim\.venv\Scripts\python.exe' -ArgumentList '-m','streamlit','run','app\streamlit_app.py','--server.port','8501','--server.headless','true' -WorkingDirectory 'D:\DSHSYBA\vpp_sim'; for ($i=0; $i -lt 40; $i++) { Start-Sleep -Seconds 1; if (Get-NetTCPConnection -LocalPort 8501 -State Listen -ErrorAction SilentlyContinue) { $up=$true; break } } }; if ($up) { Write-Host 'Ready. Opening browser.' } else { Write-Host 'FAILED: port 8501 not listening. Check .venv and port usage.'; pause; exit 1 }"
if errorlevel 1 exit /b 1
set "URL=http://localhost:8501/?r=%RANDOM%%RANDOM%"
if exist "C:\Program Files\Google\Chrome\Application\chrome.exe" (
  start "" "C:\Program Files\Google\Chrome\Application\chrome.exe" --new-window "%URL%"
) else (
  start "" "%URL%"
)
exit /b 0