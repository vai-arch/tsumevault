@echo off
rem Programa la pasada diaria (diario.bat --auto) en el Programador de tareas de Windows.
rem   .\diario_programar.bat          todos los dias a las 21:07
rem   .\diario_programar.bat 08:43    a otra hora
rem   .\diario_programar.bat quitar   la borra
rem Si el PC esta apagado a esa hora, se lanza al encenderlo. Tambien con bateria, y espera a que haya red. Se ejecuta con tu usuario y con la sesion abierta
rem (kifubara_bajar necesita el Chrome de kifubara con tu sesion).
setlocal
set "HORA=%~1"
if "%HORA%"=="" set "HORA=21:07"
if /i "%HORA%"=="quitar" (
  powershell -NoProfile -Command "Unregister-ScheduledTask -TaskName 'TsumeVault diario' -Confirm:$false"
  goto fin
)
powershell -NoProfile -Command "$a = New-ScheduledTaskAction -Execute '%~dp0diario.bat' -Argument '--auto' -WorkingDirectory '%~dp0'; $t = New-ScheduledTaskTrigger -Daily -At '%HORA%'; $s = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RunOnlyIfNetworkAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 4) -MultipleInstances IgnoreNew; Register-ScheduledTask -TaskName 'TsumeVault diario' -Action $a -Trigger $t -Settings $s -Force | Out-Null; 'Programada. Proxima ejecucion:'; (Get-ScheduledTask -TaskName 'TsumeVault diario' | Get-ScheduledTaskInfo).NextRunTime"
:fin
pause
