@echo off
chcp 65001 >nul 2>&1
title 兰州金控应收账款统计系统 - 公网服务

echo ================================================================
echo   兰州金控应收账款统计系统 - 公网启动
echo ================================================================
echo.

REM 检查Flask服务器是否已运行
curl -s -o nul -w "%%{http_code}" http://localhost:5000/login 2>nul | findstr /C:"200" /C:"302" >nul
if %ERRORLEVEL%==0 (
    echo [OK] Flask服务器已在运行
) else (
    echo [启动] 正在启动Flask服务器...
    start /B "" "C:\Users\HP\.workbuddy\binaries\python\versions\3.13.12\python.exe" "C:\Users\HP\WorkBuddy\Claw\应收账款统计系统\run.py"
    timeout /t 5 /nobreak >nul
    echo [OK] Flask服务器已启动
)

echo.
echo [启动] 正在建立公网隧道...
echo.

REM 使用localtunnel建立公网隧道
call npx --yes localtunnel --port 5000

echo.
echo ================================================================
echo   系统已启动！
echo.
echo   公网地址: 见上方 "your url is: https://xxx.loca.lt"
echo.
echo   管理员: 管理员 / 123456
echo   投资主体: 金控公司/资管公司/基金公司/担保公司
echo            数产公司/财控供应链公司/北京兰州宾馆
echo   密码均为: 123456
echo.
echo   注意: 本电脑需保持开机，关闭窗口将断开连接
echo ================================================================
echo.
pause
