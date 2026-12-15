@echo off
chcp 65001 >nul
title Установка / обновление плагина XYZ
echo.
echo  Установка / обновление плагина XYZ для pyRevit.
echo  Свежий код будет взят с https://github.com/Budzhak/XYZ
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_xyz.ps1"
if errorlevel 1 (
  echo.
  echo  Не получилось. Пришлите текст ошибки в Telegram: @db (канал @xyz_for_revit)
  echo.
  pause
)
