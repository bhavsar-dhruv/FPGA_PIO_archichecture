@echo off
title PIO Workbench
python -B "%~dp0dashboard\app.py"
if errorlevel 1 pause
