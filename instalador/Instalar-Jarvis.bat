@echo off
setlocal
title Instalador do Jarvis
if not exist "%~dp0arquivos\instalador.py" (
  echo Extraia o ZIP inteiro antes: botao direito no arquivo, "Extrair tudo".
  pause
  exit /b 1
)
call :achar
if defined PY goto abrir
echo Python nao encontrado. Instalando o Python 3.13...
where winget >nul 2>nul
if errorlevel 1 goto sempython
winget install -e --id Python.Python.3.13 --scope user --accept-source-agreements --accept-package-agreements
call :achar
if defined PY goto abrir
:sempython
echo.
echo Nao consegui instalar o Python. Baixe o Python 3.13 em:
echo https://www.python.org/downloads/windows/
echo Depois abra este instalador de novo.
pause
exit /b 1

:abrir
echo Abrindo o instalador...
"%PY%" "%~dp0arquivos\instalador.py" %*
set ERRO=%errorlevel%
if not "%ERRO%"=="0" if "%~1"=="" pause
exit /b %ERRO%

:achar
set "PY="
for %%V in (3.13 3.12 3.11) do if not defined PY (
  for /f "delims=" %%P in ('py -%%V -c "import sys,tkinter;print(sys.executable)" 2^>nul') do set "PY=%%P"
)
if defined PY exit /b 0
for %%V in (313 312 311) do (
  if not defined PY if exist "%LocalAppData%\Programs\Python\Python%%V\python.exe" set "PY=%LocalAppData%\Programs\Python\Python%%V\python.exe"
  if not defined PY if exist "%ProgramFiles%\Python%%V\python.exe" set "PY=%ProgramFiles%\Python%%V\python.exe"
)
exit /b 0
