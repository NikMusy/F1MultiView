@echo off
chcp 65001 >nul
title Проверка MAC-адресов
color 0A

echo ============================================
echo      ПРОВЕРКА MAC-АДРЕСОВ АДАПТЕРОВ
echo ============================================
echo Дата и время: %date% %time%
echo ============================================
echo.

echo [АКТИВНЫЕ АДАПТЕРЫ - MAC-АДРЕСА]
echo --------------------------------------------
wmic nic where "NetEnabled=TRUE" get Name, MACAddress, NetConnectionStatus /format:list 2>nul | findstr /v "^$"

echo.
echo ============================================
echo [ВСЕ АДАПТЕРЫ (включая отключённые)]
echo --------------------------------------------
wmic nic get Name, MACAddress, NetEnabled /format:list 2>nul | findstr /v "^$"

echo.
echo ============================================
echo [ЧЕРЕЗ IPCONFIG - АКТИВНЫЕ ПОДКЛЮЧЕНИЯ]
echo --------------------------------------------
ipconfig /all | findstr /i "физический\Physical\MAC\Ethernet\Wireless\Wi-Fi\адаптер\adapter\описание\Description"

echo.
echo ============================================
echo [ДЕТАЛЬНАЯ СВОДКА - ТОЛЬКО MAC]
echo --------------------------------------------

setlocal enabledelayedexpansion
set count=0

for /f "tokens=1,2 delims=," %%a in ('wmic nic where "MACAddress IS NOT NULL" get Name^,MACAddress /format:csv 2^>nul ^| findstr /v "^$" ^| findstr /v "Node"') do (
    set "adapter=%%a"
    set "mac=%%b"
    if not "!mac!"=="" (
        set /a count+=1
        echo [!count!] MAC: !mac!
        echo      Адаптер: !adapter!
        echo.
    )
)

echo Всего найдено адаптеров с MAC: !count!
echo.
echo ============================================
echo Нажмите любую клавишу для выхода...
pause >nul
