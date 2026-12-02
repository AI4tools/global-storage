@echo off
setlocal
set MSVC=C:\Program Files\Microsoft Visual Studio\2022\Enterprise\VC\Tools\MSVC\14.44.35207
set SDK=C:\Program Files (x86)\Windows Kits\10
set SDKV=10.0.26100.0
set INCLUDE=%MSVC%\include;%SDK%\Include\%SDKV%\ucrt;%SDK%\Include\%SDKV%\shared;%SDK%\Include\%SDKV%\um
set LIB=%MSVC%\lib\x64;%SDK%\Lib\%SDKV%\ucrt\x64;%SDK%\Lib\%SDKV%\um\x64
set PATH=%MSVC%\bin\Hostx64\x64;%PATH%
cl /nologo /utf-8 /TC /Ivendor /FeC:\temp\mz_msvc.exe C:\temp\mz_test.c vendor\miniz.c vendor\miniz_tdef.c vendor\miniz_tinfl.c vendor\miniz_zip.c
if errorlevel 1 exit /b 1
C:\temp\mz_msvc.exe
