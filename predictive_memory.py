"""NitroStabilizer - predictive memory pressure controller (Windows 11).
Default is read-only. Run --self-test without dependencies.
"""
import argparse
from collections import deque
from dataclasses import dataclass
import math
import os
import statistics
import sys
import time
import unittest

MIB = 1024 ** 2
ALLOWED = {"chrome.exe", "msedge.exe", "firefox.exe", "opera.exe",
           "brave.exe", "notepad.exe"}
RESERVE = 1536
RECOVER = 2048
HORIZON = 60
COOLDOWN = 30

@dataclass(frozen=True)
class Decision:
    state: str
    forecast_mib: float
    slope: float

def decide(history, disk_ok, reserve=RESERVE):
    """Use actual available memory (including reclaimable cache), not percent used."""
    if len(history) < 8 or history[-1][0] - history[0][0] < 7:
        return Decision("warming", history[-1][1], 0)
    x = [t - history[0][0] for t, _ in history]
    y = [a for _, a in history]
    mx, my = statistics.mean(x), statistics.mean(y)
    den = sum((t-mx)**2 for t in x)
    slope = sum((t-mx)*(a-my) for t,a in zip(x,y)) / den if den else 0
    predicted = max(0, y[-1] + min(0, slope)*HORIZON)
    if not disk_ok:
        state = "disk_guard"
    elif y[-1] <= 512:
        state = "critical"
    elif predicted <= reserve or y[-1] <= reserve:
        state = "prevent"
    elif y[-1] >= RECOVER and predicted >= RECOVER:
        state = "recover"
    else:
        state = "hold"
    return Decision(state, predicted, slope)

def disk_safe(prev, cur, dt):
    """Aggregate disk I/O guard, not an SSD-specific measurement."""
    if prev is None or cur is None or dt <= 0:
        return False
    fields = ("read_count", "write_count", "read_time", "write_time",
              "read_bytes", "write_bytes")
    try:
        d = {k: getattr(cur,k)-getattr(prev,k) for k in fields}
    except (AttributeError, TypeError):
        return False
    if any(v < 0 for v in d.values()):
        return False
    ops = d["read_count"] + d["write_count"]
    latency = (d["read_time"] + d["write_time"])/ops if ops else 0
    throughput = (d["read_bytes"] + d["write_bytes"])/MIB/dt
    return latency < 10 and throughput < 100

def same_identity(process, stamp):
    return process.is_running() and process.create_time() == stamp

def windows_api():
    import ctypes as c
    from ctypes import wintypes as w
    k = c.WinDLL("kernel32", use_last_error=True)
    u = c.WinDLL("user32", use_last_error=True)
    k.OpenProcess.argtypes = [w.DWORD,w.BOOL,w.DWORD]
    k.OpenProcess.restype = w.HANDLE
    k.CloseHandle.argtypes = [w.HANDLE]
    k.CloseHandle.restype = w.BOOL
    for fn in (k.GetProcessInformation,k.SetProcessInformation):
        fn.argtypes = [w.HANDLE,c.c_int,c.c_void_p,w.DWORD]
        fn.restype = w.BOOL
    k.ProcessIdToSessionId.argtypes = [w.DWORD,c.POINTER(w.DWORD)]
    k.ProcessIdToSessionId.restype = w.BOOL
    u.GetForegroundWindow.restype = w.HWND
    u.GetWindowThreadProcessId.argtypes = [w.HWND,c.POINTER(w.DWORD)]
    u.GetWindowThreadProcessId.restype = w.DWORD

    def session(pid):
        value = w.DWORD()
        if not k.ProcessIdToSessionId(pid,c.byref(value)):
            raise c.WinError(c.get_last_error())
        return value.value

    def foreground():
        value = w.DWORD()
        hwnd = u.GetForegroundWindow()
        if not hwnd or not u.GetWindowThreadProcessId(hwnd,c.byref(value)):
            return None
        return value.value

    def get(h):
        value = w.ULONG()
        if not k.GetProcessInformation(h,0,c.byref(value),c.sizeof(value)):
            raise c.WinError(c.get_last_error())
        return value.value

    def set_priority(h, priority):
        value = w.ULONG(priority)
        if not k.SetProcessInformation(h,0,c.byref(value),c.sizeof(value)):
            raise c.WinError(c.get_last_error())

    def open_handle(pid):
        # PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_SET_INFORMATION
        h = k.OpenProcess(0x1000 | 0x0200,False,pid)
        if not h:
            raise c.WinError(c.get_last_error())
        return h

    return session, foreground, get, set_priority, open_handle, k.CloseHandle

def main(args):
    if sys.platform != "win32":
        raise SystemExit("Windows 11 required; use --self-test on other systems.")
    import psutil
    session, foreground, get, set_priority, open_handle, close = windows_api()
    me = psutil.Process()
    game = psutil.Process(args.game_pid)
    owner = me.username().casefold()
    my_session = session(me.pid)
    if game.username().casefold() != owner or session(game.pid) != my_session:
        raise SystemExit("Game must belong to your own interactive session.")
    stamp = game.create_time()
    targets = {}
    for pid in set(args.background_pid):
        try:
            p = psutil.Process(pid)
            if (p.name().lower() in ALLOWED and p.username().casefold() == owner
                    and session(pid) == my_session and pid not in (me.pid,game.pid)):
                targets[pid] = (p,p.create_time())
            else:
                print("Skipped unauthorized target:",pid)
        except (psutil.Error,OSError):
            print("Unavailable target:",pid)
    changed = {}
    history = deque(maxlen=15)
    previous = None
    last_time = None
    last_action = -math.inf
    recover_ticks = 0
    prevent_ticks = 0

    def protected():
        # Fail closed if foreground or game process tree cannot be inspected.
        fg = foreground()
        if fg is None:
            raise OSError("No foreground process")
        fg_name = psutil.Process(fg).name().casefold()
        return ({game.pid, me.pid, fg} | {p.pid for p in game.children(recursive=True)}
                | {p.pid for p in game.parents()}), fg_name

    def restore(pid):
        h, old = changed[pid]
        try:
            # Don't overwrite a priority another application has since changed.
            if get(h) == 3:
                set_priority(h,old)
                print("Restored:",pid,flush=True)
        except OSError as e:
            p, born = targets[pid]
            if same_identity(p,born):
                print("Restore failed; retrying while running:",pid,e,flush=True)
                return
        finally:
            pass
        close(h)
        del changed[pid]

    print("APPLY" if args.apply else "DRY RUN", "Game PID:",game.pid,
          "Authorized background PIDs:",list(targets),flush=True)
    try:
        while same_identity(game,stamp):
            now = time.monotonic()
            avail = psutil.virtual_memory().available/MIB
            try:
                disk = psutil.disk_io_counters()
            except (RuntimeError,OSError,psutil.Error):
                disk = None
            safe = disk_safe(previous,disk,now-last_time) if last_time is not None else False
            previous,last_time = disk,now
            history.append((now,avail))
            result = decide(history,safe)
            print(f"{result.state}: available={avail:.0f} MiB; forecast60s={result.forecast_mib:.0f} MiB; slope={result.slope:.1f} MiB/s",flush=True)
            try:
                excluded, fg_name = protected()
                for pid in list(changed):
                    p,born = targets[pid]
                    if not same_identity(p,born) or pid in excluded or p.name().casefold() == fg_name:
                        restore(pid)
            except (psutil.Error,OSError):
                for pid in list(changed):
                    restore(pid)
                time.sleep(1)
                continue
            recover_ticks = recover_ticks+1 if result.state == "recover" else 0
            prevent_ticks = prevent_ticks+1 if result.state in ("prevent","critical") else 0
            if recover_ticks >= 10 or result.state == "disk_guard":
                for pid in list(changed):
                    restore(pid)
            if prevent_ticks >= 3 and now-last_action >= COOLDOWN:
                last_action = now
                for pid,(p,born) in targets.items():
                    if pid in excluded or pid in changed:
                        continue
                    h = None
                    try:
                        if not same_identity(p,born) or p.name().casefold() == fg_name:
                            continue
                        if p.memory_info().rss < 128*MIB:
                            continue
                        # One candidate per interval; never explicitly trim the working set.
                        if not args.apply:
                            print("Would lower memory priority:",pid,flush=True)
                            break
                        h = open_handle(pid)
                        if not same_identity(p,born):
                            continue
                        old = get(h)
                        if old > 3:
                            set_priority(h,3)
                            changed[pid] = (h,old)
                            h = None
                            print("Lowered memory priority:",pid,flush=True)
                            break
                    except (psutil.Error,OSError) as e:
                        print("Target skipped:",pid,e,flush=True)
                    finally:
                        if h:
                            close(h)
            time.sleep(1)
    except (KeyboardInterrupt,psutil.NoSuchProcess):
        pass
    finally:
        for pid in list(changed):
            try:
                restore(pid)
            except (psutil.Error,OSError) as e:
                print("Restore error:",pid,e,flush=True)
        for pid,(h,old) in changed.items():
            print("Priority may remain changed until process restart:",pid,flush=True)
            close(h)

class Tests(unittest.TestCase):
    def test_predict(self):
        h = [(i,2500-i*25) for i in range(15)]
        self.assertEqual(decide(h,True).state,"prevent")
    def test_stable(self):
        self.assertEqual(decide([(i,2500) for i in range(15)],True).state,"recover")
    def test_disk_guard(self):
        self.assertEqual(decide([(i,1000) for i in range(15)],False).state,"disk_guard")
    def test_warming(self):
        self.assertEqual(decide([(0,500)],True).state,"warming")
    def test_critical(self):
        self.assertEqual(decide([(i,400) for i in range(15)],True).state,"critical")
    def test_no_disk_data(self):
        self.assertFalse(disk_safe(None,None,1))
    def test_busy_disk(self):
        from types import SimpleNamespace as N
        a = N(read_count=0,write_count=0,read_time=0,write_time=0,read_bytes=0,write_bytes=0)
        b = N(read_count=10,write_count=0,read_time=150,write_time=0,read_bytes=1000,write_bytes=0)
        self.assertFalse(disk_safe(a,b,1))
    def test_idle_disk(self):
        from types import SimpleNamespace as N
        a = N(read_count=0,write_count=0,read_time=0,write_time=0,read_bytes=0,write_bytes=0)
        self.assertTrue(disk_safe(a,a,1))

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test",action="store_true")
    parser.add_argument("--game-pid",type=int)
    parser.add_argument("--background-pid",type=int,action="append",default=[])
    parser.add_argument("--apply",action="store_true")
    args = parser.parse_args()
    if args.self_test:
        unittest.main(argv=[sys.argv[0]])
    else:
        if not args.game_pid:
            parser.error("--game-pid is required")
        main(args)
