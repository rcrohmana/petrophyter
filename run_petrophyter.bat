@echo off
rem Launch the current source in this folder by double-clicking this file.
rem
rem   run_petrophyter.bat          start the app, no console window
rem   run_petrophyter.bat debug    keep the console open to read errors
rem
rem Uses the "mldl" conda env wherever conda keeps it, then falls back to a conda
rem base env that has the required packages. To force another Python, set
rem PETROPHYTER_ENV to the folder that contains its python.exe.

setlocal
cd /d "%~dp0"

set "ENV_DIR="
set "ENV_NAME=mldl"

if defined PETROPHYTER_ENV (
    call :try "%PETROPHYTER_ENV%"
    goto :found
)

rem Usual places first, then every env that conda has on record.
call :try "%USERPROFILE%\.conda\envs\%ENV_NAME%"
for %%R in ("%USERPROFILE%\anaconda3" "%USERPROFILE%\miniconda3" "%ProgramData%\anaconda3" "%ProgramData%\miniconda3") do call :try "%%~R\envs\%ENV_NAME%"
if exist "%USERPROFILE%\.conda\environments.txt" (
    for /f "usebackq delims=" %%E in ("%USERPROFILE%\.conda\environments.txt") do if /i "%%~nxE"=="%ENV_NAME%" call :try "%%~E"
)
for %%R in ("%USERPROFILE%\anaconda3" "%USERPROFILE%\miniconda3" "%ProgramData%\anaconda3" "%ProgramData%\miniconda3") do call :try "%%~R"

:found
if not defined ENV_DIR goto :no_python

rem Make conda DLLs resolvable without "conda activate".
set "PATH=%ENV_DIR%;%ENV_DIR%\Library\bin;%ENV_DIR%\Scripts;%PATH%"

if /i "%~1"=="debug" goto :debug
start "" "%ENV_DIR%\pythonw.exe" main.py
exit /b 0

:debug
echo Python: %ENV_DIR%\python.exe
echo Source: %CD%
"%ENV_DIR%\python.exe" -c "import version; print('Petrophyter', version.APP_VERSION_DISPLAY)"
echo.
"%ENV_DIR%\python.exe" main.py
set "EXIT_CODE=%errorlevel%"
echo.
echo Petrophyter exited with code %EXIT_CODE%.
pause
exit /b %EXIT_CODE%

:no_python
echo [x] No Python environment with the Petrophyter packages was found.
if defined PETROPHYTER_ENV echo     PETROPHYTER_ENV is set to "%PETROPHYTER_ENV%".
echo.
echo     Set up the "%ENV_NAME%" env from an Anaconda Prompt in this folder:
echo         conda create -n %ENV_NAME% python=3.13
echo         conda activate %ENV_NAME%
echo         pip install -r requirements.txt
echo.
pause
exit /b 1

rem Set ENV_DIR to %1 if it is a Python with the required packages; the first match wins.
:try
if defined ENV_DIR exit /b 0
if not exist "%~1\python.exe" exit /b 0
"%~1\python.exe" -c "import sys, importlib.util as u; sys.exit(any(u.find_spec(m) is None for m in ('PyQt6', 'lasio', 'pandas', 'scipy', 'matplotlib')))" >nul 2>&1
if errorlevel 1 (
    echo [!] Skipped "%~1": required packages are missing.
    exit /b 0
)
set "ENV_DIR=%~1"
exit /b 0
