@echo off
rem Starts the String Emotizer. On the first run uv fetches Python and the packages (pyproject.toml,
rem uv.lock); nothing else has to be installed.
rem   run.bat                      the page in the browser, on the usual port (5858)
rem   run.bat 5860                 the page on another port
rem   run.bat piece.mid            the page with that file open (a port may follow: run.bat piece.mid 5860)
rem   run.bat list piece.mid       a command of the program (list, render): whatever is written goes to it
rem kill.bat ends the servers that are running, whatever their ports.
where uv >nul 2>nul
if errorlevel 1 (
  echo uv was not found. Install it once ^(https://docs.astral.sh/uv/^):
  echo   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
  echo and run this file again.
  pause
  exit /b 1
)
if /i "%~1"=="list" goto command
if /i "%~1"=="render" goto command

rem The page. When it could not be started (the port is taken, say) the window stays open, so
rem that what was said can be read after a double click.
if "%~1"=="" (
  uv run --project "%~dp0." string-emotizer serve
) else (
  uv run --project "%~dp0." string-emotizer %*
)
if errorlevel 1 pause
exit /b

:command
uv run --project "%~dp0." string-emotizer %*
