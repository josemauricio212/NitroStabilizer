"""Local PresentMon CSV analysis and controlled A/B comparisons."""
import argparse
from collections import Counter
import csv
from dataclasses import dataclass
import json
import math
from pathlib import Path

from calibration_rules import ADVICE, classify

MAX_BYTES = 100 * 1024 * 1024
MAX_ROWS = 250_000


@dataclass(frozen=True)
class Capture:
    app: str
    frames: tuple[float, ...]

    def metrics(self, fps_goal=60):
        if not isinstance(fps_goal, (int, float)) or not 20 <= fps_goal <= 360:
            raise ValueError('Meta de FPS deve estar entre 20 e 360.')
        n = len(self.frames)
        ordered = sorted(self.frames)
        p = lambda q: ordered[math.ceil(n * q) - 1]
        cutoff = 2000 / fps_goal
        return dict(frames=n, duration_s=sum(self.frames) / 1000,
                    fps=n * 1000 / sum(self.frames), p50_ms=p(.5),
                    p95_ms=p(.95), p99_ms=p(.99), hitch_ms=cutoff,
                    hitch_pct=100 * sum(x > cutoff for x in self.frames) / n)


def _headers(reader):
    return {x.strip().casefold(): x for x in (reader.fieldnames or [])}


def _numeric(value):
    try:
        x = float(value)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def _check_size(path):
    if Path(path).stat().st_size > MAX_BYTES:
        raise ValueError('CSV acima de 100 MiB. Capture um trecho menor.')


def read_capture(path, process=None):
    _check_size(path)
    counts = Counter()
    samples = {}
    with open(path, encoding='utf-8-sig', newline='') as source:
        reader = csv.DictReader(source)
        headers = _headers(reader)
        if 'msbetweenpresents' not in headers or 'application' not in headers:
            raise ValueError('Use um CSV do PresentMon com Application e MsBetweenPresents.')
        def field(row, name):
            return (row.get(headers.get(name), '') or '').strip()
        for i, row in enumerate(reader, 1):
            if i > MAX_ROWS:
                raise ValueError('CSV acima de 250.000 linhas. Capture um trecho menor.')
            app = field(row, 'application')
            if not app or (process and app.casefold() != process.strip().casefold()):
                continue
            frame = _numeric(field(row, 'msbetweenpresents'))
            if frame is None or not 0 < frame <= 3_600_000:
                continue
            key = (app.casefold(), field(row, 'processid'), field(row, 'swapchainaddress'))
            counts[key] += 1
            samples.setdefault(key, []).append(frame)
    if not counts:
        raise ValueError('Nenhum quadro válido para esse executável.')
    if len({key[0] for key in counts}) > 1:
        raise ValueError('CSV contém vários aplicativos. Informe o executável do jogo, ex.: re4.exe.')
    if len({key[1] for key in counts}) > 1:
        raise ValueError('CSV contém várias sessões do mesmo executável. Faça uma captura por sessão.')
    key, n = counts.most_common(1)[0]
    if n < .9 * sum(counts.values()):
        raise ValueError('Há várias cadeias de apresentação relevantes. Recapture só o jogo e o trecho medido, sem menus ou overlays.')
    frames = tuple(samples[key])
    if len(frames) < 120:
        raise ValueError('Captura curta: obtenha pelo menos 120 quadros válidos; prefira 30–60 segundos.')
    return Capture(key[0], frames)


def read_telemetry(path, installed_gib):
    """Summarize a NitroStabilizer log; not frame-synchronized."""
    _check_size(path)
    if not math.isfinite(installed_gib) or installed_gib <= 0:
        raise ValueError('Informe a RAM instalada em GiB como número positivo.')
    columns = dict(cpu_pct='cpu_peak_pct', gpu_pct='gpu_pct', vram_pct='vram_pct',
                   temp_c='gpu_temp_c', ram_pct='available_mib')
    values = {k: [] for k in columns}
    with open(path, encoding='utf-8-sig', newline='') as source:
        reader = csv.DictReader(source)
        headers = _headers(reader)
        if not {'available_mib', 'cpu_peak_pct', 'timestamp'} <= headers.keys():
            raise ValueError('O arquivo não é um CSV de sessão do NitroStabilizer.')
        for i, row in enumerate(reader, 1):
            if i > MAX_ROWS:
                raise ValueError('CSV de sessão acima de 250.000 linhas.')
            for k, col in columns.items():
                value = _numeric(row.get(headers.get(col)))
                limit = installed_gib * 1024 if k == 'ram_pct' else (120 if k == 'temp_c' else 100)
                if value is not None and 0 <= value <= limit:
                    values[k].append(100 * (1 - value / limit) if k == 'ram_pct' else value)
    out = {}
    for key, points in values.items():
        if len(points) >= 3:
            points.sort()
            out[key] = points[math.ceil(.9 * len(points)) - 1]
    return out


def compare(a, b, fps_goal=60, telemetry=None):
    if a.app != b.app:
        raise ValueError('As duas capturas devem ser do mesmo executável.')
    first, second = a.metrics(fps_goal), b.metrics(fps_goal)
    supplied = telemetry or {}
    flags = classify(**supplied, hitch_pct=second['hitch_pct'])
    return dict(game=a.app, fps_goal=fps_goal, before=first, after=second,
                delta_p99_ms=second['p99_ms'] - first['p99_ms'],
                delta_hitch_pp=second['hitch_pct'] - first['hitch_pct'],
                telemetry=supplied, suspects=[dict(id=k, title=ADVICE[k][0], action=ADVICE[k][1]) for k in flags])


def main(argv=None):
    parser = argparse.ArgumentParser(description='Compare dois CSVs PresentMon sem alterar o Windows.')
    parser.add_argument('before')
    parser.add_argument('after')
    parser.add_argument('--process', help='Executável do jogo (por exemplo re4.exe)')
    parser.add_argument('--fps', type=int, default=60)
    parser.add_argument('--telemetry', help='CSV de sessão Nitro correspondente à captura B')
    parser.add_argument('--ram-gib', type=float, default=8)
    parser.add_argument('--disk-ms', type=float, help='Latência medida no SSD do jogo na captura B; opcional')
    args = parser.parse_args(argv)
    try:
        if Path(args.before).resolve() == Path(args.after).resolve():
            raise ValueError('Selecione dois arquivos CSV diferentes.')
        a, b = (read_capture(file, args.process) for file in (args.before, args.after))
        sensors = read_telemetry(args.telemetry, args.ram_gib) if args.telemetry else {}
        if args.disk_ms is not None:
            if not math.isfinite(args.disk_ms) or not 0 <= args.disk_ms <= 1e6:
                raise ValueError('Latência de disco inválida.')
            sensors['disk_ms'] = args.disk_ms
        print(json.dumps(compare(a, b, args.fps, sensors), ensure_ascii=True, indent=2))
    except (OSError, UnicodeError, ValueError, csv.Error) as error:
        parser.exit(1, f'Erro: {error}\n')


if __name__ == '__main__':
    main()
