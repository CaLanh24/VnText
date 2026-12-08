@echo off
rem One-command setup after git clone. See docs\NEW_MACHINE.md.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0release\setup_machine.ps1" %*
