@echo off
setlocal EnableExtensions EnableDelayedExpansion

rem =====================================================================
rem  JoyOfThisDay — установка и автозапуск "навсегда".
rem
rem  Что делает:
rem   1) создаёт/обновляет .venv и ставит зависимости из requirements.txt
rem   2) при первом запуске создаёт .env из .env.example и просит заполнить
rem   3) регистрирует scripts\watcher.py как автозапускаемую службу Windows
rem      через nssm (tools\nssm.exe) — служба сама поднимается после
rem      перезагрузки сервера и сама перезапускается, если процесс упадёт
rem   4) запускает/перезапускает службу
rem
rem  Запускать от имени администратора. Достаточно запустить один раз;
rem  повторный запуск (например после git pull) безопасно обновит venv
rem  и перезапустит службу.
rem =====================================================================

cd /d "%~dp0"

net session >nul 2>&1
if not %errorlevel%==0 (
    echo [!] Похоже, скрипт запущен НЕ от имени администратора.
    echo     Установка службы через nssm требует прав администратора.
    echo     Кликните правой кнопкой на install_and_run.bat -^> "Запуск от имени администратора".
    pause
    exit /b 1
)

echo === 1/5: ищу Python ===
where py >nul 2>&1
if %errorlevel%==0 (
    set "PY=py -3"
) else (
    where python >nul 2>&1
    if %errorlevel%==0 (
        set "PY=python"
    ) else (
        echo [!] Python не найден в PATH. Установите Python 3.11+ с python.org
        echo     ^(галка "Add python.exe to PATH" при установке^) и запустите снова.
        pause
        exit /b 1
    )
)

echo === 2/5: .venv и зависимости ===
if not exist ".venv\Scripts\python.exe" (
    echo Создаю .venv ...
    %PY% -m venv .venv
    if not exist ".venv\Scripts\python.exe" (
        echo [!] Не удалось создать .venv
        pause
        exit /b 1
    )
)
set "VENV_PY=%CD%\.venv\Scripts\python.exe"

"%VENV_PY%" -m pip install --upgrade pip -q
"%VENV_PY%" -m pip install -r requirements.txt -q
if not %errorlevel%==0 (
    echo [!] Не удалось установить зависимости из requirements.txt
    pause
    exit /b 1
)

echo === 3/5: .env ===
if not exist ".env" (
    if exist ".env.example" (
        copy /y ".env.example" ".env" >nul
        echo [!] Создан .env из .env.example — откройте его и заполните
        echo     BOT_TOKEN и ADMIN_CHAT_ID, затем запустите install_and_run.bat ещё раз.
        pause
        exit /b 1
    ) else (
        echo [!] Нет ни .env, ни .env.example — нечего скопировать.
        pause
        exit /b 1
    )
)
findstr /R /C:"^BOT_TOKEN=..*" ".env" >nul
if not %errorlevel%==0 (
    echo [!] В .env не заполнен BOT_TOKEN. Откройте .env, впишите токен от @BotFather
    echo     и запустите install_and_run.bat ещё раз.
    pause
    exit /b 1
)

echo === 4/5: nssm ===
if not exist "tools\nssm.exe" (
    echo [!] Не найден tools\nssm.exe
    echo     Скачайте nssm ^(https://nssm.cc/download^), возьмите nssm.exe
    echo     из папки win64 и положите его в tools\nssm.exe, затем запустите
    echo     install_and_run.bat снова.
    pause
    exit /b 1
)

set "SERVICE=JoyWatcher"
sc query "%SERVICE%" >nul 2>&1
if %errorlevel%==0 (
    echo Служба %SERVICE% уже установлена — обновляю параметры и перезапускаю...
    tools\nssm.exe stop "%SERVICE%" >nul 2>&1
) else (
    echo Устанавливаю службу %SERVICE% ...
    tools\nssm.exe install "%SERVICE%" "%VENV_PY%"
)

rem На случай, если бот/вотчер когда-то были запущены не через эту службу
rem (вручную, из консоли, из старой версии службы и т.п.) — иначе старый
rem процесс останется висеть, будет держать long polling Telegram, и новая
rem служба будет либо конфликтовать с ним, либо вы продолжите видеть старое
rem поведение бота даже после обновления кода.
echo Проверяю и останавливаю старые процессы бота (если остались)...
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'python.exe' -and $_.ExecutablePath -ieq '%VENV_PY%' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }" >nul 2>&1

tools\nssm.exe set "%SERVICE%" Application "%VENV_PY%"
tools\nssm.exe set "%SERVICE%" AppParameters "-u scripts\watcher.py run"
tools\nssm.exe set "%SERVICE%" AppDirectory "%CD%"
tools\nssm.exe set "%SERVICE%" Start SERVICE_AUTO_START
tools\nssm.exe set "%SERVICE%" AppExit Default Restart
tools\nssm.exe set "%SERVICE%" AppRestartDelay 5000
if not exist "logs" mkdir "logs"
tools\nssm.exe set "%SERVICE%" AppStdout "%CD%\logs\service_stdout.log"
tools\nssm.exe set "%SERVICE%" AppStderr "%CD%\logs\service_stderr.log"
tools\nssm.exe set "%SERVICE%" AppRotateFiles 1
tools\nssm.exe set "%SERVICE%" AppRotateBytes 5242880

echo === 5/5: запуск ===
tools\nssm.exe start "%SERVICE%"

timeout /t 3 /nobreak >nul
echo.
echo --- Статус службы ---
tools\nssm.exe status "%SERVICE%"
echo --- Последние строки лога вотчера (logs\watcher_joybot.log) ---
powershell -NoProfile -Command "if (Test-Path 'logs\watcher_joybot.log') { Get-Content 'logs\watcher_joybot.log' -Tail 15 } else { Write-Host '(лога пока нет)' }"
echo ---------------------

echo.
echo Готово. Служба "%SERVICE%" установлена и запущена.
echo Она сама стартует при загрузке Windows и сама перезапускается,
echo если процесс вотчера упадёт (падение самого бота вотчер обрабатывает
echo по своей логике — см. ReadMe.md).
echo.
echo Если статус выше не "SERVICE_RUNNING", или в логе видна ошибка —
echo пришлите этот вывод для диагностики, не гадая вслепую.
echo.
echo Управление:
echo   tools\nssm.exe status %SERVICE%
echo   tools\nssm.exe restart %SERVICE%
echo   tools\nssm.exe stop %SERVICE%
echo   tools\nssm.exe remove %SERVICE% confirm   ^(полностью удалить службу^)
echo.
pause
