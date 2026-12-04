@echo off
setlocal
set "LUNA_DIR=C:\Luna_Intelligent_Decision"
set "LUNA_PYTHON=%LUNA_DIR%\.venv\Scripts\python.exe"

if not exist "%LUNA_DIR%\main.py" (
  echo Luna entry point was not found: "%LUNA_DIR%\main.py"
  goto FAILED
)
if not exist "%LUNA_PYTHON%" (
  echo Luna Python environment was not found: "%LUNA_PYTHON%"
  goto FAILED
)
pushd "%LUNA_DIR%" || goto FAILED

rem Match main.py: shell variables override the project's .env file.
set "LUNA_LAUNCH_PORT="
for /f "delims=" %%P in ('call "%LUNA_PYTHON%" -c "import os; from dotenv import dotenv_values; p=int(os.getenv('LUNA_PORT') or dotenv_values('.env').get('LUNA_PORT') or 8000); assert 1 <= p <= 65535, 'Invalid LUNA_PORT'; print(p)"') do set "LUNA_LAUNCH_PORT=%%P"
if not defined LUNA_LAUNCH_PORT (
  echo Unable to read Luna's port. Check LUNA_PORT and the Python environment.
  popd
  goto FAILED
)
set "LUNA_URL=http://127.0.0.1:%LUNA_LAUNCH_PORT%/"
if /i "%~1"=="--check" (
  echo Launcher configuration OK.
  echo Python: "%LUNA_PYTHON%"
  echo Dashboard: %LUNA_URL%
  popd
  exit /b 0
)

call :CHECK_LUNA
if errorlevel 2 goto PORT_CONFLICT
if not errorlevel 1 goto OPEN_BROWSER

echo Starting Luna from "%LUNA_DIR%"...
rem START preserves an earlier nonzero ERRORLEVEL even when it succeeds.
rem Clear the expected "not ready yet" result before checking launch errors.
"%ComSpec%" /d /c exit 0
start "Luna server" /D "%LUNA_DIR%" "%ComSpec%" /d /k ""%LUNA_PYTHON%" "%LUNA_DIR%\main.py""
if errorlevel 1 (
  echo Unable to open the Luna server window.
  popd
  goto FAILED
)

echo Waiting for Luna at %LUNA_URL%...
for /L %%N in (1,1,90) do (
  call :CHECK_LUNA
  if errorlevel 2 goto PORT_CONFLICT
  if not errorlevel 1 goto OPEN_BROWSER
  timeout /t 1 /nobreak >nul
)
echo Luna did not become ready. Check the Luna server window for errors.
popd
goto FAILED

:CHECK_LUNA
powershell -NoProfile -Command "try { $q = [System.Net.HttpWebRequest]::Create($env:LUNA_URL); $q.Proxy = $null; $q.Timeout = 2000; $r = $q.GetResponse(); try { $s = New-Object System.IO.StreamReader($r.GetResponseStream()); try { $html = $s.ReadToEnd() } finally { $s.Dispose() }; if ([int]$r.StatusCode -eq 200 -and $html -match '<title>Luna \| Decision Intelligence</title>') { exit 0 }; exit 2 } finally { $r.Dispose() } } catch { if ($_.Exception.InnerException.Response -or $_.Exception.Response) { exit 2 }; exit 1 }"
exit /b %ERRORLEVEL%

:PORT_CONFLICT
echo Port %LUNA_LAUNCH_PORT% is responding, but it is not the Luna dashboard.
echo Close the other service or change LUNA_PORT before starting Luna.
popd
goto FAILED

:OPEN_BROWSER
set "CHROME=%ProgramFiles%\Google\Chrome\Application\chrome.exe"
if not exist "%CHROME%" set "CHROME=%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"
if not exist "%CHROME%" set "CHROME=%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"
if exist "%CHROME%" (
  start "" "%CHROME%" "%LUNA_URL%"
) else (
  start "" "%LUNA_URL%"
)
popd
exit /b 0

:FAILED
if /i not "%~1"=="--check" pause
exit /b 1
