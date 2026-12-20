@echo off
setlocal

echo Building Project 81 TCP Echo Server...
go build -o server.exe ./src
if errorlevel 1 (
    echo Build failed.
    exit /b 1
)
echo Build completed: server.exe
endlocal
