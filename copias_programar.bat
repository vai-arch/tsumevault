@echo off
rem TC: programa copias_bajar.bat --auto en el Programador de tareas de Windows. Es para el ordenador de apoyo (el portatil):
rem trae del servidor las copias de seguridad y lo nuevo del archivo; no sube nada ni usa kifubara (de eso se encarga
rem diario_programar.bat, en UN solo ordenador).
rem   .\copias_programar.bat          todos los dias a las 13:21
rem   .\copias_programar.bat 08:43    a otra hora
rem   .\copias_programar.bat quitar   la borra
rem Si el PC esta apagado a esa hora, se lanza al encenderlo. Tambien con bateria, y espera a que haya red.
setlocal
set "HORA=%~1"
if "%HORA%"=="" set "HORA=13:21"
if /i "%HORA%"=="quitar" (
  powershell -NoProfile -Command "Unregister-ScheduledTask -TaskName 'TsumeVault copias' -Confirm:$false"
  goto fin
)
powershell -NoProfile -Command "$a = New-ScheduledTaskAction -Execute '%~dp0copias_bajar.bat' -Argument '--auto' -WorkingDirectory '%~dp0'; $t = New-ScheduledTaskTrigger -Daily -At '%HORA%'; $s = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RunOnlyIfNetworkAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 4) -MultipleInstances IgnoreNew; Register-ScheduledTask -TaskName 'TsumeVault copias' -Action $a -Trigger $t -Settings $s -Force | Out-Null; 'Programada. Proxima ejecucion:'; (Get-ScheduledTask -TaskName 'TsumeVault copias' | Get-ScheduledTaskInfo).NextRunTime"
:fin
pause
