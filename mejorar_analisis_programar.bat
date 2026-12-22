@echo off
rem Programa el analisis diario de mis partidas (mejorar_analisis.bat --auto) en el Programador de tareas de Windows.
rem   .\mejorar_analisis_programar.bat          todos los dias a las 21:37
rem   .\mejorar_analisis_programar.bat 08:43    a otra hora
rem   .\mejorar_analisis_programar.bat quitar   la borra
rem Si el PC esta apagado a esa hora, se lanza al encenderlo. Tambien con bateria, y espera a que haya red. Se ejecuta con tu usuario y con la sesion abierta.
rem Solo en el PC con tarjeta grafica. Lo que hizo la ultima vez queda en mejorar_analisis.log
setlocal
set "HORA=%~1"
if "%HORA%"=="" set "HORA=21:37"
if /i "%HORA%"=="quitar" (
  powershell -NoProfile -Command "Unregister-ScheduledTask -TaskName 'TsumeVault analisis' -Confirm:$false"
  goto fin
)
powershell -NoProfile -Command "$a = New-ScheduledTaskAction -Execute '%~dp0mejorar_analisis.bat' -Argument '--auto' -WorkingDirectory '%~dp0'; $t = New-ScheduledTaskTrigger -Daily -At '%HORA%'; $s = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RunOnlyIfNetworkAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 4) -MultipleInstances IgnoreNew; Register-ScheduledTask -TaskName 'TsumeVault analisis' -Action $a -Trigger $t -Settings $s -Force | Out-Null; 'Programada. Proxima ejecucion:'; (Get-ScheduledTask -TaskName 'TsumeVault analisis' | Get-ScheduledTaskInfo).NextRunTime"
:fin
pause
