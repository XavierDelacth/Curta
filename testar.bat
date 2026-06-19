@echo off
cd /d "%~dp0"
echo ========================================
echo  A correr testes...
echo ========================================
call .\venv\Scripts\activate.bat
set PYTHONPATH=%CD%
pytest tests/ -v --tb=short
echo.
echo ========================================
set /p DUMMY=Pressione ENTER para fechar...
