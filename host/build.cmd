@echo off
setlocal
if "%OPENBHD_REPORTS%"=="0" set "CL=/DOPENBHD_NO_REPORTS %CL%"
if "%~1"=="" exit /b 2
set "native=%~f1\native"
call "%~f1\msvc.cmd" || exit /b 1
if not exist dist mkdir dist
pushd dist || exit /b 1
cl %compile% /bigobj /utf-8 /DNOMINMAX /I"%native%" "%~dp0main.cpp" "%native%\scene.cpp" "%native%\runtime.cpp" "%native%\events.cpp" "%native%\routes.cpp" "%native%\landscape.cpp" "%native%\wac.cpp" "%native%\world.cpp" /link %linkopts% /OUT:openbhd-host.exe ws2_32.lib winmm.lib gdi32.lib user32.lib
set "result=%errorlevel%"
popd
exit /b %result%
