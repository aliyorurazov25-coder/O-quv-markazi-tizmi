@echo off
chcp 65001 >nul
title O'quv markazi tizimi
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  where python >nul 2>nul
  if errorlevel 1 (
    echo [XATO] Python o'rnatilmagan. https://www.python.org saytidan Python 3.12+ ni o'rnating.
    pause
    exit /b 1
  )
  echo Birinchi ishga tushirish: virtual muhit yaratilmoqda...
  python -m venv .venv || (echo [XATO] Virtual muhit yaratilmadi & pause & exit /b 1)
  ".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || (echo [XATO] Kutubxonalar o'rnatilmadi & pause & exit /b 1)
)

".venv\Scripts\python.exe" -u run.py
pause
