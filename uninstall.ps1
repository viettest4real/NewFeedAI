﻿# ==============================================================================
# daily-radar Windows Uninstaller
# Cleanly removes the scheduled task and .venv without touching your config/notes.
# ==============================================================================

$ErrorActionPreference = "Stop"

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
[Console]::InputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8

$TaskName = "DailyRadar-12h-Digest"

if ($PSScriptRoot -and (Test-Path $PSScriptRoot)) {
    Set-Location $PSScriptRoot
}

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  DAILY-RADAR - Gỡ cài đặt tác vụ & môi trường ảo" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

# Remove scheduled task if registered
$existingTask = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($existingTask) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Host "[OK] Đã xóa tác vụ Windows Task Scheduler '$TaskName'." -ForegroundColor Green
}
else {
    Write-Host "[i] Không tìm thấy tác vụ '$TaskName' trong Task Scheduler." -ForegroundColor Gray
}

# Remove virtual environment
if (Test-Path ".venv") {
    Write-Host "[i] Đang xóa thư mục môi trường ảo .venv..." -ForegroundColor Cyan
    Remove-Item -Recurse -Force ".venv"
    Write-Host "[OK] Đã xóa .venv." -ForegroundColor Green
}
else {
    Write-Host "[i] Không tìm thấy thư mục .venv." -ForegroundColor Gray
}

# Optionally remove secrets and logs
if (Test-Path ".env") {
    $rmEnv = Read-Host "Bạn có muốn xóa luôn file cấu hình bí mật .env không? (y/N)"
    if ($rmEnv -match "^[yYcC]") {
        Remove-Item -Force ".env"
        Write-Host "[OK] Đã xóa .env." -ForegroundColor Green
    }
}

if (Test-Path "data\run.log") {
    $rmLog = Read-Host "Bạn có muốn xóa file log data\run.log không? (y/N)"
    if ($rmLog -match "^[yYcC]") {
        Remove-Item -Force "data\run.log"
        Write-Host "[OK] Đã xóa data\run.log." -ForegroundColor Green
    }
}

Write-Host "`n[Hoàn tất] Đã dọn dẹp sạch sẽ daily-radar." -ForegroundColor Cyan
