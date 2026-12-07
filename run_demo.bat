@echo off
chcp 65001 >nul
cd /d "%~dp0"
title IoT MQTT Demo

:menu
cls
echo ==================================================
echo    IoT MQTT Demo  -  Python 3.14 + paho-mqtt
echo ==================================================
echo.
echo    1. Hello MQTT   (one shot, send 5 messages)
echo    2. Device sim   (continuous send, Ctrl+C stop)
echo    3. Subscriber   (continuous receive, Ctrl+C stop)
echo    0. Exit
echo.
echo ==================================================
echo   Tip: open TWO windows, run 2 in one,
echo        run 3 in the other. Then watch.
echo ==================================================
echo.
set /p c=Choose [0-3]: 

if "%c%"=="1" python 01_hello_mqtt.py
if "%c%"=="2" python 02_device_sim.py
if "%c%"=="3" python 03_subscriber.py
if "%c%"=="0" exit /b

echo.
echo ----- finished, press any key to return -----
pause >nul
goto menu