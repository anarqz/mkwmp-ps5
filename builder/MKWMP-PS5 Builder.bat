@echo off
rem MKWMP-PS5 Builder: double-click to open the window. Needs Python 3 from python.org (it includes tkinter).
setlocal
set "SCRIPT=%~dp0mkwmp_ps5_builder.py"

rem The Python launcher (py/pyw) first: python.org installs it. pyw has no console window.
py -3 -c "import tkinter" >nul 2>nul
if not errorlevel 1 (
    start "" pyw -3 "%SCRIPT%"
    exit /b 0
)

rem Then python/pythonw on PATH. "python" may be the Microsoft Store stub, so it is tried, not just looked up.
python -c "import tkinter" >nul 2>nul
if not errorlevel 1 (
    where pythonw >nul 2>nul && (
        start "" pythonw "%SCRIPT%"
        exit /b 0
    )
    python "%SCRIPT%"
    exit /b
)

echo.
echo   MKWMP-PS5 Builder needs Python 3 (with tkinter, included by default).
echo.
echo   Get it from https://www.python.org/downloads/  and install it with the default options,
echo   then double-click "MKWMP-PS5 Builder.bat" again.
echo.
pause
exit /b 1
