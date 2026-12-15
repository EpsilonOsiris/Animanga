@echo off
rem Lanzador de doble clic para Windows: llama a run.ps1.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run.ps1" %*
pause
