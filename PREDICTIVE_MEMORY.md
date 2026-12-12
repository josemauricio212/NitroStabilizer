# Predictive Memory Engine (experimental)

Windows 11, Python 3.10+, psutil. Standalone CLI, not yet wired to the GUI. Default is observation only; no admin privileges required.

## Usage
- `python predictive_memory.py --hardware-info` inventories manufacturer, model, CPU, GPU names, usable RAM and pagefile storage. Windows CIM/Storage queries are read-only, local and time-limited. If inaccessible, values are unknown.
- Start the game, identify its PID and the PID of a permitted idle browser in Task Manager > Details.
- `python predictive_memory.py --game-pid 1234 --background-pid 5678 --profile auto --learn` (replace example PIDs). Use the project's virtual-environment Python if necessary.
- Add `--apply` only after observing behavior. With `--learn`, application sessions read the previously learned estimate but do not train on interventions.
- `--profile acer|universal|battery|safe` selects an explicit profile; auto detects Acer. On battery or failed battery query, no priority changes; safe is always observation only.
- Ctrl+C or closing the game attempts restoration. Do not run alongside another optimizer.
- `python predictive_memory.py --self-test` runs sixteen tests (native API round-trip only runs on Windows); no psutil needed.

## Policies
Usable RAM tiers approximately correspond to 4, 8, 16, 32 and 64+ GiB nominal; reserve targets are 768, 1536, 2048, 3072 and 4096 MiB, respectively (capped at 30% for tiny systems). Rolling 15 samples, forecast horizon 60 seconds. Three consecutive pressure decisions, one candidate per cooldown. Acer Nitro/Predator with confirmed NVMe on AC: 25-second cooldown; other profiles 30 seconds. Recovery after ten consecutive recovery decisions above the reserve plus hysteresis. Battery profile polls every three seconds.

The pagefile drive is mapped to a disk using Storage cmdlets; NVMe is identified by bus, SATA/SAS SSD or HDD by unique serial and media type where accessible. Unknown, external, HDD, absent pagefile or less than 8 GiB free on any pagefile volume at startup means observation only. The I/O guard uses aggregate counters, not per-drive pagefile latency; missing data prevents intervention. Free space on each known pagefile volume is checked every ten seconds and immediately before each intervention. The pagefile mapping itself is detected at startup. No pagefile settings are changed. Windows chooses whether pages are reclaimed, compressed or paged. Keep system-managed pagefile enabled on internal SSD.

Learning is optional and local: after at least 60 valid slopes in an observation session, store a bounded 90th-percentile rate estimate with hashed executable identity under %LOCALAPPDATA%\NitroStabilizer\memory_learning.json. No raw executable path, no network. History never causes an intervention alone, and at most amplifies current falling-memory rate by 50%. Delete this JSON file to reset learning. No learning in apply sessions.

Only same-owner, same-session, explicitly permitted browser/notepad PIDs are eligible. Game, game ancestors/descendants, foreground executable and controller excluded; foreground and battery are rechecked before mutation. No process termination, forced working-set trim, registry edits, driver installs, DLL injection or NitroSense changes. Normal exit attempts priority restoration; force-kill/access failure may require restarting the affected app. Do not assume antivirus or anti-cheat compatibility is certified. Actual Windows inventory, API calls, GUI, games and hardware compatibility need validation. Compare identical gameplay sessions using PresentMon frametimes and available RAM/disk I/O; a lower RAM number alone is not evidence of improvement.

References:
- https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-setprocessinformation
- https://learn.microsoft.com/en-us/windows/win32/cimwin32prov/win32-pagefileusage
- https://learn.microsoft.com/en-us/powershell/module/storage/get-disk
- https://learn.microsoft.com/en-us/powershell/module/storage/get-physicaldisk
