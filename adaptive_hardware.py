"""Read-only hardware inventory, conservative policy and optional local learning."""
from dataclasses import dataclass
from collections import deque
import hashlib
import json
import math
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile

MIB = 1024**2

# Fixed, local PowerShell query. No user input, network, registry writes or elevation.
INVENTORY = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$c = Get-CimInstance Win32_ComputerSystem
$cpu = @(Get-CimInstance Win32_Processor | ForEach-Object {$_.Name})
$gpu = @(Get-CimInstance Win32_VideoController | ForEach-Object {$_.Name})
$pages = @()
try {
  $physical = @(Get-PhysicalDisk -ErrorAction Stop)
} catch { $physical = @() }
try {
  foreach ($p in @(Get-CimInstance Win32_PageFileUsage)) {
    $kind = 'unknown'
    $drive = ''
    $freeMiB = 0
    try {
      $drive = $p.Name.Substring(0,1)
      $d = Get-Partition -DriveLetter $drive | Get-Disk
      $bus = [string]$d.BusType
      $serial = ([string]$d.SerialNumber).Trim()
      $match = @($physical | Where-Object {$serial -ne '' -and ([string]$_.SerialNumber).Trim() -eq $serial})
      if ($bus -eq 'NVMe') {$kind = 'nvme'}
      elseif ($bus -eq 'USB') {$kind = 'external'}
      elseif ($match.Count -eq 1) {
        if ([string]$match[0].MediaType -eq 'HDD') {$kind = 'hdd'}
        elseif ([string]$match[0].MediaType -eq 'SSD' -and $bus -in @('SATA','ATA','SAS')) {$kind = 'ssd'}
      }
      $freeMiB = [math]::Floor((Get-Volume -DriveLetter $drive).SizeRemaining / 1MB)
    } catch {}
    $pages += @{kind=$kind; drive=$drive; free_mib=$freeMiB}
  }
} catch {}
@{manufacturer=[string]$c.Manufacturer; model=[string]$c.Model; cpu=$cpu; gpu=$gpu; pagefiles=$pages} | ConvertTo-Json -Depth 5 -Compress
"""

def inventory():
    if sys.platform != "win32":
        return {}
    root = os.environ.get("SystemRoot", r"C:\Windows")
    exe = Path(root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    try:
        result = subprocess.run(
            [str(exe), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", INVENTORY],
            capture_output=True, encoding="utf-8", errors="replace", timeout=15,
            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0), check=True)
        data = json.loads(result.stdout)
        return data if isinstance(data,dict) else {}
    except (OSError,ValueError,subprocess.SubprocessError):
        return {}

@dataclass(frozen=True)
class Policy:
    profile: str
    reserve: int
    recover: int
    critical: int
    cooldown: int
    interval: int
    max_latency: float
    max_throughput: float
    storage: str
    active: bool
    reason: str

def reserve_for(total_mib):
    if not math.isfinite(total_mib) or total_mib <= 0:
        raise ValueError("RAM must be positive")
    # Windows usable memory can be slightly below the nominal installed tier.
    for upper, reserve in [(4608,768),(9216,1536),(18432,2048),(36864,3072),(math.inf,4096)]:
        if total_mib <= upper:
            return min(reserve,max(128,int(total_mib*.30)))

def page_storage(info):
    pages = info.get("pagefiles")
    if not isinstance(pages,list) or not pages:
        return "unknown",False
    try:
        kinds = {p["kind"] for p in pages}
        enough = all(float(p["free_mib"]) >= 8192 for p in pages)
    except (KeyError,TypeError,ValueError):
        return "unknown",False
    if kinds == {"nvme"}:
        return "nvme",enough
    if kinds <= {"nvme","ssd"}:
        return "ssd",enough
    if "external" in kinds:
        return "external",False
    if "hdd" in kinds:
        return "hdd",False
    return "unknown",False

def policy(total_mib, info, profile="auto", on_battery=False):
    reserve = reserve_for(total_mib)
    recover = reserve + max(256,reserve//3)
    critical = max(128,min(512,reserve//3))
    storage, enough = page_storage(info)
    acer = "acer" in str(info.get("manufacturer","")).casefold()
    model = str(info.get("model","")).casefold()
    selected = "acer" if profile == "auto" and acer else ("universal" if profile == "auto" else profile)
    if on_battery or selected == "battery":
        return Policy("battery",reserve,recover,critical,60,3,5,30,storage,False,"battery: observation only")
    if selected == "safe":
        return Policy("safe",reserve,recover,critical,60,2,5,30,storage,False,"safe: observation only")
    active = storage in {"nvme","ssd"} and enough
    # Acer gaming profile modestly shorter cooldown on confirmed NVMe only.
    gaming = selected == "acer" and acer and ("nitro" in model or "predator" in model or model.startswith(("anv","an5","ph","pt")))
    return Policy(selected,reserve,recover,critical,25 if gaming and storage=="nvme" else 30,
                  1,10 if storage=="nvme" else 5,100 if storage=="nvme" else 50,
                  storage,active,"ready" if active else "pagefile storage unknown/slow or less than 8 GiB free")

class Learner:
    """Opt-in. Only store hashed executable identity and a bounded numeric summary."""
    def __init__(self, executable, enabled, root=None):
        self.enabled = enabled
        self.key = hashlib.sha256(os.path.normcase(executable).encode("utf-8")).hexdigest()
        self.path = Path(root or os.environ.get("LOCALAPPDATA", str(Path.home()))) / "NitroStabilizer" / "memory_learning.json"
        self.samples = deque(maxlen=1200)
        self.prior = 0.0
        if enabled:
            try:
                if self.path.stat().st_size > 256000:
                    return
                with self.path.open(encoding="utf-8") as f:
                    data = json.load(f)
                value = float(data.get(self.key,0))
                if math.isfinite(value):
                    self.prior = min(128,max(0,value))
            except (OSError,ValueError,TypeError,AttributeError):
                pass

    def observe(self,slope):
        if self.enabled and math.isfinite(slope):
            self.samples.append(min(128,max(0,-slope)))

    def save(self):
        if not self.enabled or len(self.samples) < 60:
            return
        samples = sorted(self.samples)
        estimate = samples[math.ceil(len(samples)*.90)-1]
        data = {}
        tmp = None
        try:
            if self.path.exists() and self.path.stat().st_size <= 256000:
                with self.path.open(encoding="utf-8") as f:
                    old = json.load(f)
                if isinstance(old,dict):
                    data = {k:v for k,v in old.items() if isinstance(k,str) and len(k)==64
                            and type(v) in (int,float) and math.isfinite(v) and 0<=v<=128}
            data.pop(self.key,None)
            data[self.key] = round(.5*self.prior+.5*estimate if self.prior else estimate,2)
            self.path.parent.mkdir(parents=True,exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=self.path.parent,delete=False) as f:
                tmp = Path(f.name)
                json.dump(dict(list(data.items())[-128:]),f)
            os.replace(tmp,self.path)
        except (OSError,ValueError,TypeError):
            print("Learning summary not saved.",flush=True)
        finally:
            if tmp is not None:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
