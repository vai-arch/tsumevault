@echo off
rem Programa la copia diaria de los videos (videos_copiar.bat --auto) en el Programador de tareas de Windows.
rem   .\videos_copiar_programar.bat          todos los dias a las 22:13
rem   .\videos_copiar_programar.bat 08:43    a otra hora
rem   .\videos_copiar_programar.bat quitar   la borra
rem Si el PC esta apagado a esa hora, se lanza al encenderlo. Tambien con bateria, y espera a que haya red. Se ejecuta con tu usuario y con la sesion abierta.
rem Solo en el PC que guarda las copias. Lo que hizo la ultima vez queda en videos\videos_copiar.log
setlocal
set "HORA=%~1"
if "%HORA%"=="" set "HORA=22:13"
if /i "%HORA%"=="quitar" (
  powershell -NoProfile -Command "Unregister-ScheduledTask -TaskName 'TsumeVault videos' -Confirm:$false"
  goto fin
)
powershell -NoProfile -Command "$a = New-ScheduledTaskAction -Execute '%~dp0videos_copiar.bat' -Argument '--auto' -WorkingDirectory '%~dp0'; $t = New-ScheduledTaskTrigger -Daily -At '%HORA%'; $s = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RunOnlyIfNetworkAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 4) -MultipleInstances IgnoreNew; Register-ScheduledTask -TaskName 'TsumeVault videos' -Action $a -Trigger $t -Settings $s -Force | Out-Null; 'Programada. Proxima ejecucion:'; (Get-ScheduledTask -TaskName 'TsumeVault videos' | Get-ScheduledTaskInfo).NextRunTime"
:fin
pause
