@echo off
"%~dp0..\.venv\Scripts\python.exe" -X utf8 -I "%~dp0entry.py" %*
exit /b %errorlevel%
