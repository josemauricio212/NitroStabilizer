"""NitroStabilizer - predictive memory pressure controller (Windows 11).
Default is read-only. Run --self-test without dependencies.
"""
import argparse
from collections import deque
from dataclasses import dataclass
import math
import os
import statistics
import shutil
import subprocess
import sys
import time
import unittest
from adaptive_hardware import inventory, policy, Learner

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

def decide(history, disk_ok, reserve=RESERVE, recover=RECOVER, critical=512, prior=0):
    """Use actual available memory (including reclaimable cache), not percent used."""
    if len(history) < 8 or history[-1][0] - history[0][0] < 7:
        return Decision("warming", history[-1][1], 0)
    x = [t - history[0][0] for t, _ in history]
    y = [a for _, a in history]
    mx, my = statistics.mean(x), statistics.mean(y)
    den = sum((t-mx)**2 for t in x)
    slope = sum((t-mx)*(a-my) for t,a in zip(x,y)) / den if den else 0
    rate = max(0, -slope)
    # Historical rate can amplify a current decline, never trigger alone.
    rate = max(rate, min(prior, rate*1.5)) if rate >= 1 else rate
    predicted = max(0, y[-1] - rate*HORIZON)
    if not disk_ok:
        state = "disk_guard"
    elif y[-1] <= critical:
        state = "critical"
    elif predicted <= reserve or y[-1] <= reserve:
        state = "prevent"
    elif y[-1] >= recover and predicted >= recover:
        state = "recover"
    else:
        state = "hold"
    return Decision(state, predicted, slope)

def disk_safe(prev, cur, dt, max_latency=10, max_throughput=100):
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
    return latency < max_latency and throughput < max_throughput

def same_identity(process, stamp):
    import psutil
    try:
        return process.is_running() and process.create_time() == stamp
    except (psutil.Error, OSError):
        return False

def page_space_ok(info, usage=shutil.disk_usage):
    """Recheck free space on every known pagefile volume; fail closed."""
    pages = info.get("pagefiles", [])
    if not pages:
        return False
    try:
        for page in pages:
            drive = page["drive"]
            if not isinstance(drive, str) or len(drive) != 1 or drive.upper() not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
                return False
            if usage(drive + ":/").free < 8192*MIB:
                return False
        return True
    except (OSError, KeyError, TypeError):
        return False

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
    info = inventory()
    total = psutil.virtual_memory().total / MIB
    print('Hardware:', info, 'usable RAM MiB:', round(total), flush=True)
    if args.hardware_info:
        return
    session, foreground, get, set_priority, open_handle, close = windows_api()
    me = psutil.Process()
    game = psutil.Process(args.game_pid)
    owner = me.username().casefold()
    my_session = session(me.pid)
    if game.username().casefold() != owner or session(game.pid) != my_session:
        raise SystemExit("Game must belong to your own interactive session.")
    stamp = game.create_time()
    try:
        learner = Learner(game.exe() if args.learn else '', args.learn)
    except (psutil.Error, OSError):
        print("Executable unavailable: local learning disabled.", flush=True)
        learner = Learner('', False)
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
    last_profile = None
    last_space_check = -math.inf
    space_ok = False

    def battery_mode():
        try:
            battery = psutil.sensors_battery()
            return battery is not None and battery.power_plugged is not True
        except (OSError, RuntimeError, psutil.Error):
            return True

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
            # Keep the original handle for retry unless exit is confirmed.
            p, born = targets[pid]
            try:
                exited = not p.is_running()
            except (psutil.Error, OSError):
                exited = False
            if not exited:
                print("Restore failed; retrying while running:",pid,e,flush=True)
                return
        close(h)
        del changed[pid]

    print("APPLY" if args.apply else "DRY RUN", "Game PID:",game.pid,
          "Authorized background PIDs:",list(targets),flush=True)
    try:
        while same_identity(game,stamp):
            now = time.monotonic()
            avail = psutil.virtual_memory().available/MIB
            pcy = policy(total, info, args.profile, battery_mode())
            if pcy != last_profile:
                history.clear()
                recover_ticks = prevent_ticks = 0
                print('Policy:', pcy, flush=True)
                last_profile = pcy
            try:
                disk = psutil.disk_io_counters()
            except (RuntimeError,OSError,psutil.Error):
                disk = None
            if now-last_space_check >= 10:
                space_ok = page_space_ok(info)
                last_space_check = now
            safe = pcy.active and space_ok and disk_safe(previous,disk,now-last_time,pcy.max_latency,pcy.max_throughput) if last_time is not None else False
            if not pcy.active:
                for pid in list(changed):
                    restore(pid)
            previous,last_time = disk,now
            history.append((now,avail))
            result = decide(history,safe,pcy.reserve,pcy.recover,pcy.critical,learner.prior)
            # Train only on sessions that do not apply interventions.
            if not args.apply and result.state != 'warming':
                learner.observe(result.slope)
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
                time.sleep(pcy.interval)
                continue
            recover_ticks = recover_ticks+1 if result.state == "recover" else 0
            prevent_ticks = prevent_ticks+1 if result.state in ("prevent","critical") else 0
            if recover_ticks >= 10 or result.state == "disk_guard":
                for pid in list(changed):
                    restore(pid)
            if pcy.active and space_ok and prevent_ticks >= 3 and now-last_action >= pcy.cooldown:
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
                        fresh_excluded, fresh_fg = protected()
                        if pid in fresh_excluded or p.name().casefold() == fresh_fg or battery_mode() or not page_space_ok(info):
                            continue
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
            time.sleep(pcy.interval)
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
        if not args.apply:
            learner.save()

class Tests(unittest.TestCase):
    def test_live_disk_space(self):
        from types import SimpleNamespace
        info = {"pagefiles":[{"drive":"C"}]}
        self.assertTrue(page_space_ok(info,lambda _:SimpleNamespace(free=9000*MIB)))
        self.assertFalse(page_space_ok(info,lambda _:SimpleNamespace(free=7000*MIB)))
        self.assertFalse(page_space_ok({"pagefiles":[{"drive":"bad"}]}))
        def denied(_):
            raise OSError("unavailable")
        self.assertFalse(page_space_ok(info,denied))

    @unittest.skipUnless(sys.platform == "win32", "Windows API only")
    def test_native_priority_roundtrip(self):
        # Only a disposable child owned by the test; never a user's app.
        session, fg, get, set_priority, open_handle, close = windows_api()
        with subprocess.Popen([sys.executable,"-c","import time; time.sleep(30)"]) as child:
            try:
                h = open_handle(child.pid)
                try:
                    old = get(h)
                    target = 3 if old != 3 else 2
                    try:
                        set_priority(h,target)
                        self.assertEqual(get(h),target)
                    finally:
                        set_priority(h,old)
                    self.assertEqual(get(h),old)
                finally:
                    close(h)
            finally:
                child.terminate()
                child.wait(timeout=10)

    def test_hardware_tiers(self):
        from adaptive_hardware import reserve_for
        self.assertEqual([reserve_for(n) for n in (4096,8192,16384,32768,65536)],
                         [768,1536,2048,3072,4096])
    def test_profiles(self):
        info = {"manufacturer":"Acer","model":"Nitro ANV15","pagefiles":[{"kind":"nvme","free_mib":30000}]}
        p = policy(8192,info)
        self.assertTrue(p.active)
        self.assertEqual(p.profile,"acer")
        self.assertEqual(p.cooldown,25)
        self.assertFalse(policy(8192,info,on_battery=True).active)
        self.assertFalse(policy(8192,info,"safe").active)
        self.assertEqual(policy(8192,info,"universal").profile,"universal")
    def test_unknown_storage(self):
        self.assertFalse(policy(8192,{}).active)
    def test_disk_profiles(self):
        for kind in ("hdd","external","unknown"):
            self.assertFalse(policy(8192,{"pagefiles":[{"kind":kind,"free_mib":30000}]}).active)
        self.assertTrue(policy(8192,{"pagefiles":[{"kind":"ssd","free_mib":30000}]}).active)
        self.assertFalse(policy(8192,{"pagefiles":[{"kind":"nvme","free_mib":1000}]}).active)
    def test_learning_no_decline(self):
        self.assertEqual(decide([(i,2500) for i in range(15)],True,prior=128).state,"recover")
    def test_learning_local(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as d:
            a = Learner("example.exe",True,d)
            for _ in range(60):
                a.observe(-20)
            a.save()
            self.assertEqual(Learner("example.exe",True,d).prior,20)
            self.assertEqual(Learner("other.exe",True,d).prior,0)
            self.assertEqual(Learner("example.exe",False,d).prior,0)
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
    parser.add_argument("--profile",choices=["auto","acer","universal","battery","safe"],default="auto")
    parser.add_argument("--hardware-info",action="store_true")
    parser.add_argument("--learn",action="store_true",help="Opt-in local learning from observation sessions")
    args = parser.parse_args()
    if args.self_test:
        unittest.main(argv=[sys.argv[0]])
    else:
        if not args.game_pid and not args.hardware_info:
            parser.error("--game-pid is required")
        main(args)
