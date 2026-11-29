@echo off
setlocal
cd /d "%~dp0"
if not exist logs mkdir logs
call ".venv\Scripts\activate.bat" || (echo [erro] .venv nao encontrado & exit /b 1)
echo ==== %date% %time% ==== >> logs\run.log
python main.py --all --deploy >> logs\run.log 2>&1
set RC=%ERRORLEVEL%
call deactivate
exit /b %RC%
