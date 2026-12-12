# Predictive Memory Engine (experimental)

Windows 11, Python 3.10+, psutil (already used by NitroStabilizer).
Standalone prototype; not yet wired to the GUI.

1. Open the game and Task Manager > Details. Find the real game PID and the PID of an idle browser process you explicitly permit.
2. In the project directory run:
   `python predictive_memory.py --game-pid 1234 --background-pid 5678`
   Replace sample PIDs. Default is observation only. Use the project's virtual environment Python if needed.
3. If observations are satisfactory, add `--apply` to opt into lower memory priority. Do not run alongside another optimizer. Stop with Ctrl+C or exit the game. Background apps can become slower.
4. `python predictive_memory.py --self-test` tests pure rule logic without psutil.

The rolling 15-sample regression estimates available RAM 60 seconds ahead. The initial reserve is 1536 MiB; intervention requires three consecutive pressure decisions. At most one process is changed per 30 seconds, with an aggregate disk I/O guard. After 10 recovery decisions above 2048 MiB, priorities are restored. The game, its process tree, foreground app and other processes outside the narrow browser/notepad allowlist are excluded. PID identity, owner and session are checked. Only memory priority is changed; no forced working-set trimming, termination, DLL injection, registry or pagefile changes. Windows decides if pages are reclaimed, compressed or paged to disk. Keep system-managed pagefile enabled on the internal NVMe.

Normal exit attempts to restore original priorities; abrupt termination or access failure can prevent restoration. Restart affected apps if necessary. Aggregate disk metrics do not identify pagefile traffic or the individual SSD; missing metrics block intervention. Forecast and thresholds are heuristics, not guarantees. No benchmark, game compatibility or Windows API integration validation on the Acer yet. Compare identical gameplay sessions with/without apply using PresentMon frametimes, memory availability and disk metrics; do not infer gain from RAM availability alone.

Microsoft documentation:
- https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-setprocessinformation
- https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/ns-processthreadsapi-memory_priority_information
- https://learn.microsoft.com/en-us/windows/client-management/introduction-page-file
