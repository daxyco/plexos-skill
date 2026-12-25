# Runs one model with the local PLEXOS engine and stops it when it needs too much memory or time.
#   powershell -ExecutionPolicy Bypass -File run_local.ps1 <db.xml> "<model>" <output folder> [-MaxMB 6000] [-MaxSeconds 560]
# Data files are read relative to the folder of the database, PLEXOS_SolverParam.xml too. Output: <output folder>\Model <model> Solution ...
param([Parameter(Mandatory)][string]$Database, [Parameter(Mandatory)][string]$Model, [Parameter(Mandatory)][string]$Out, [int]$MaxMB = 6000, [int]$MaxSeconds = 560,
      [string]$Exe = 'C:\Program Files\Energy Exemplar\PLEXOS 10.0\PLEXOS64.exe')
$Database = (Resolve-Path $Database).Path; $Out = (Resolve-Path $Out).Path; $log = Join-Path $Out "$Model.txt"
$p = Start-Process $Exe -ArgumentList "`"$Database`"", '-n', '-o', "`"$Out`"", '-m', "`"$Model`"" -WorkingDirectory (Split-Path $Database) -PassThru -WindowStyle Hidden -RedirectStandardOutput $log -RedirectStandardError "$log.err"
$null = $p.Handle   # keeps the exit code readable after the process ends
$p.PriorityClass = 'BelowNormal'; $peak = 0; $t = Get-Date; $why = ''
while (-not $p.HasExited) {
    Start-Sleep 2; $p.Refresh(); if ($p.HasExited) { break }
    $peak = [Math]::Max($peak, [int]($p.PrivateMemorySize64 / 1MB)); $s = ((Get-Date) - $t).TotalSeconds
    if ($peak -gt $MaxMB -or $s -gt $MaxSeconds) { $why = 'STOPPED at the limit, '; Stop-Process -Id $p.Id; break }
}
$ok = -not $why -and (Select-String -Path $log -Pattern 'Execution Completed' -Quiet) -and -not (Select-String -Path $log -Pattern 'Completed with Errors' -Quiet)
"$why$(if ($ok) {'finished'} else {'FAILED, read ' + $log}), peak $peak MB, $([int]((Get-Date) - $t).TotalSeconds) s"
if (-not $ok) { exit 1 }
