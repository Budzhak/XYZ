@echo off
chcp 65001 >nul
title Публикация плагина XYZ в облачную копию
echo.
echo  Публикация рабочей копии плагина XYZ в облако (Yandex.Disk).
echo  После этого на втором компьютере достаточно pyRevit - Reload.
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0sync_cloud.ps1"
if errorlevel 1 (
  echo.
  echo  Не получилось. Пришлите текст ошибки в Telegram: @db (канал @xyz_for_revit)
  echo.
  pause
)
