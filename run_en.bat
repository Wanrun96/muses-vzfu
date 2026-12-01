@echo off
rem SPDX-FileCopyrightText: 2026 Anton Rakhno
rem SPDX-License-Identifier: GPL-3.0-only
rem English interface using the Python installation supplied with QGIS.
if "%QGIS_ROOT%"=="" set "QGIS_ROOT=C:\Program Files\QGIS 4.2.3"
call "%QGIS_ROOT%\bin\python-qgis.bat" "%~dp0run_en.py" %*
