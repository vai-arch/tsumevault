@echo off
rem Informe de una competicion (docs\WORKPLAN_COMPETICIONES.md). Solo lee: no cambia nada ni usa internet.
rem   competicion_informe.bat                    World Go Immortal
rem   competicion_informe.bat <torneo>           otra que tenga fichero en kifumaster\competiciones
rem Lo deja en kifumaster\data\competiciones\<torneo>.txt
cd /d "%~dp0"
set "T=%~1"
if "%T%"=="" set "T=world-go-immortal"
python "%~dp0kifumaster\competicion_informe.py" %T%
pause
