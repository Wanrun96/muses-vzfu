@echo off
rem English interface using the Python installation supplied with QGIS.
if "%QGIS_ROOT%"=="" set "QGIS_ROOT=C:\Program Files\QGIS 4.2.3"
call "%QGIS_ROOT%\bin\python-qgis.bat" "%~dp0run_en.py" %*
