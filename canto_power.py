"""Troca reversível apenas entre planos de energia existentes no Windows."""
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import re
import subprocess
import uuid

BALANCED = '381b4222-f694-41f0-9685-ff5bb260df2e'
SAVER = 'a1841308-3541-4fab-bc81-f71556f20b4a'
TARGETS = {BALANCED, SAVER}
GUID_RE = re.compile(r'\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b', re.I)


class PowerError(RuntimeError):
    pass


class ExternalChange(PowerError):
    pass


class PowerCfg:
    def __init__(self):
        import ctypes
        buf = ctypes.create_unicode_buffer(32768)
        n = ctypes.windll.kernel32.GetSystemDirectoryW(buf, len(buf))
        if not n or n >= len(buf):
            raise PowerError('Não encontrei o diretório de sistema do Windows.')
        self.exe = str(Path(buf.value) / 'powercfg.exe')

    def command(self, *args):
        try:
            p = subprocess.run([self.exe, *args], capture_output=True, check=True,
                timeout=4, creationflags=subprocess.CREATE_NO_WINDOW)
        except (OSError, subprocess.SubprocessError) as exc:
            raise PowerError('O Windows não aceitou a operação de energia.') from exc
        return [g.lower() for g in GUID_RE.findall(p.stdout.decode('ascii', errors='ignore'))]

    def active(self):
        guids = self.command('/getactivescheme')
        if not guids:
            raise PowerError('Não consegui identificar o plano ativo.')
        return guids[0]

    def available(self):
        return set(self.command('/list'))

    def activate(self, scheme):
        self.command('/setactive', str(uuid.UUID(scheme)))


@dataclass(frozen=True)
class Record:
    original: str
    applied: str


class Journal:
    def __init__(self, path):
        self.path = Path(path)

    def read(self):
        try:
            data = json.loads(self.path.read_text(encoding='utf-8'))
            record = Record(str(uuid.UUID(data['original'])), str(uuid.UUID(data['applied'])))
            if record.applied not in TARGETS or record.original == record.applied:
                raise ValueError
            return record
        except FileNotFoundError:
            return None
        except (ValueError, TypeError, KeyError) as exc:
            raise PowerError('Registro de recuperação inválido. Nenhum plano foi alterado.') from exc

    def save(self, record):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        stage = self.path.with_suffix('.temp')
        with stage.open('w', encoding='utf-8') as stream:
            json.dump(asdict(record), stream)
            stream.flush()
            os.fsync(stream.fileno())
        stage.replace(self.path)

    def clear(self):
        self.path.unlink(missing_ok=True)


class Lease:
    def __init__(self, backend, journal):
        self.backend, self.journal = backend, journal
        self.watched = None

    def apply(self, target):
        if target not in TARGETS:
            raise PowerError('Plano fora da lista de ajustes permitidos.')
        current = self.check()
        if current == target:
            self.watched = current
            return False
        if target not in self.backend.available():
            raise PowerError('Esse plano não está disponível no seu Windows. Nada foi mudado.')
        self.restore()  # Uma troca por vez, com um único plano original.
        current = self.backend.active()
        if current == target:
            self.watched = current
            return False
        self.journal.save(Record(current, target))
        if self.backend.active() != current:
            self.journal.clear()
            raise ExternalChange('Ajuste externo detectado; automático pausado.')
        try:
            self.backend.activate(target)
            if self.backend.active() != target:
                raise PowerError('O Windows não confirmou a troca de plano.')
        except (PowerError,OSError):
            self.restore()
            raise
        self.watched = target
        return True

    def check(self):
        active = self.backend.active()
        record = self.journal.read()
        expected = self.watched or (record.applied if record else None)
        if expected is not None and active != expected:
            self.journal.clear()
            self.watched = None
            raise ExternalChange('O plano foi mudado fora do painel. Automático pausado.')
        return active

    def restore(self):
        self.watched = None
        record = self.journal.read()
        if not record:
            return False
        if self.backend.active() != record.applied:
            self.journal.clear()
            return False
        if record.original not in self.backend.available():
            raise PowerError('O plano original sumiu. Use as Opções de Energia do Windows.')
        self.backend.activate(record.original)
        if self.backend.active() != record.original:
            raise PowerError('Não consegui restaurar o plano original. Tente de novo.')
        self.journal.clear()
        return True


class FocusGate:
    def __init__(self, enter=4, leave=6):
        self.enter, self.leave = enter, leave
        self.active = False
        self.candidate_since = None

    def update(self, focused, plugged, now):
        if not plugged:
            self.candidate_since = None
            if self.active:
                self.active = False
                return False
            return None
        if focused == self.active:
            self.candidate_since = None
            return None
        if self.candidate_since is None:
            self.candidate_since = now
        if now - self.candidate_since >= (self.leave if self.active else self.enter):
            self.active = focused
            self.candidate_since = None
            return focused
        return None
