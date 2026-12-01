@echo off
rem Spustenie cez Python z QGIS:  run.bat --site modra
if "%QGIS_ROOT%"=="" set "QGIS_ROOT=C:\Program Files\QGIS 4.2.3"
call "%QGIS_ROOT%\bin\python-qgis.bat" "%~dp0run.py" %*
