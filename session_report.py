"""Offline reports for local NitroStabilizer session logs."""
import argparse
from collections import Counter
import csv
from datetime import datetime
from html import escape
from math import isfinite
from pathlib import Path
from statistics import mean

from calibration import read_capture
from core import ADVICE

FIELDS = {
    'cpu_total_pct': ('CPU total', '%'),
    'cpu_peak_pct': ('CPU: núcleo lógico mais ocupado', '%'),
    'ram_used_pct': ('RAM em uso', '%'),
    'available_mib': ('RAM disponível', 'MiB'),
    'commit_pct': ('Memória comprometida / limite', '%'),
    'gpu_pct': ('Uso da GPU', '%'),
    'vram_pct': ('Uso da VRAM', '%'),
    'gpu_temp_c': ('Temperatura da GPU', '°C'),
    'game_rss_mib': ('RAM residente do jogo', 'MiB'),
    'ssd_free_gib': ('Espaço livre no volume do Windows', 'GiB'),
    'disk_read_mibs': ('Leitura total dos discos', 'MiB/s'),
    'disk_write_mibs': ('Gravação total dos discos', 'MiB/s'),
}


def rate(previous, current, seconds):
    if (previous is None or current is None or seconds <= 0
            or any(b < a for a, b in zip(previous, current))):
        return None, None
    return tuple((b - a) / seconds / 1024**2 for a, b in zip(previous, current))


def number(value):
    try:
        result = float(value)
        return result if isfinite(result) and 0 <= result <= 1e10 else None
    except (ValueError, TypeError):
        return None


def read_session(path):
    path = Path(path)
    if path.stat().st_size > 30 * 1024**2:
        raise ValueError('Sessão acima de 30 MiB; exporte um trecho menor.')
    with path.open(encoding='utf-8-sig', newline='') as file:
        reader = csv.DictReader(file)
        if not {'timestamp', 'alerts', 'available_mib'} <= set(reader.fieldnames or []):
            raise ValueError('Selecione um CSV de sessão do NitroStabilizer.')
        rows = []
        for row in reader:
            if len(rows) >= 100_000:
                raise ValueError('Sessão acima de 100 mil amostras.')
            # Ignore malformed timestamps; old and new logs remain compatible.
            try:
                stamp = datetime.fromisoformat(row['timestamp']).timestamp()
            except (TypeError, ValueError, OverflowError, OSError):
                continue
            rows.append((stamp, row))
    if not rows:
        raise ValueError('Nenhuma amostra válida na sessão.')
    return rows


def chart(points, label):
    present = [(i, v) for i, v in enumerate(points) if v is not None]
    if len(present) < 2:
        return ''
    low = min(v for _, v in present)
    high = max(v for _, v in present)
    step = max(1, (len(points) + 179) // 180)
    picks = []
    for start in range(0, len(points), step):
        block = [(i, points[i]) for i in range(start, min(start + step, len(points)))
                 if points[i] is not None]
        if block:
            smallest, biggest = min(block, key=lambda it: it[1]), max(block, key=lambda it: it[1])
            picks.extend(sorted({smallest, biggest}))
        else:
            picks.append(None)
    spans, current = [], []
    for item in picks:
        if item is None:
            if current:
                spans.append(current)
                current = []
        else:
            i, v = item
            y = 30 if high == low else 57 - 50 * (v - low) / (high - low)
            current.append(f'{5 + 590 * i / (len(points) - 1):.1f},{y:.1f}')
    if current:
        spans.append(current)
    lines = ''.join('<polyline points="' + ' '.join(seg) +
                    '" fill="none" stroke="#66dcc3" stroke-width="2"/>'
                    for seg in spans if len(seg) > 1)
    return ('<svg viewBox="0 0 600 64" role="img" aria-label="' + escape(label, quote=True) +
            ' ao longo da sessão">' + lines + '</svg>')


def generate(path, *, frames=None, output=None, fps_goal=60, process=None):
    path = Path(path)
    rows = read_session(path)
    output = Path(output) if output is not None else path.with_suffix('.html')
    inputs = [path] + ([Path(frames)] if frames else [])
    if output.suffix.casefold() != '.html' or any(output.resolve() == p.resolve() for p in inputs):
        raise ValueError('Escolha um destino HTML separado dos arquivos de entrada.')
    game = process or next((r.get('game') for _, r in rows if r.get('game')), None)
    metrics = []
    for key, (label, unit) in FIELDS.items():
        points = [number(r.get(key)) for _, r in rows]
        valid = [v for v in points if v is not None]
        detail = (f'Mín. {min(valid):.1f} · Média {mean(valid):.1f} · Pico {max(valid):.1f} {unit}'
                  if valid else 'Não medido')
        metrics.append(f'<article><h3>{label}</h3><p>{detail}</p>'
                       f'<small>{len(valid)}/{len(rows)} amostras</small>{chart(points, label)}</article>')
    counts = Counter()
    for _, row in rows:
        counts.update(set((row.get('alerts') or '').split(';')).intersection(ADVICE))
    alerts = ''.join(f'<li><strong>{escape(key)}:</strong> em {count}/{len(rows)} amostras. '
                     f'{escape(ADVICE[key])}</li>' for key, count in counts.most_common())
    if not alerts:
        alerts = '<li>Sem alertas nas métricas medidas. Sensores ausentes não significam que está tudo normal.</li>'
    if frames:
        cap = read_capture(frames, game)
        m = cap.metrics(fps_goal)
        fps_summary = (f'<p><strong>{escape(cap.app)}</strong> · {m["fps"]:.1f} FPS médios · '
                       f'P95 {m["p95_ms"]:.1f} ms · P99 {m["p99_ms"]:.1f} ms · '
                       f'{m["hitch_pct"]:.1f}% dos quadros acima de {m["hitch_ms"]:.1f} ms · '
                       f'{m["frames"]} quadros / {m["duration_s"]:.1f} s</p>'
                       + chart(cap.frames, 'Tempo por quadro'))
    else:
        fps_summary = '<p>Não medido. Anexe uma captura CSV do PresentMon feita durante a sessão.</p>'
    ac_count = sum(str(row.get('ac', '')).casefold() == 'true' for _, row in rows)
    battery_count = sum(str(row.get('ac', '')).casefold() == 'false' for _, row in rows)
    duration = max(0, rows[-1][0] - rows[0][0])
    html = f"""<!doctype html><html lang="pt-BR"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>NitroStabilizer | Relatório da sessão</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#10141d;color:#edf2f7;font:16px/1.55 system-ui,sans-serif}}
main{{max-width:1100px;padding:32px 20px;margin:auto}}h1{{font-size:clamp(1.7rem,5vw,3rem);margin-bottom:.15em}}
h2{{margin:1.5em 0 .5em}}p{{margin:.35rem 0}}small,.muted{{color:#c1cbd9}}article{{background:#1a2130;padding:14px 16px;border:1px solid #344059;border-radius:10px}}
h3{{margin:0;font-size:1rem}}section{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,270px),1fr));gap:14px}}svg{{display:block;width:100%;margin-top:6px}}
strong{{color:#a0f5df}}li{{margin-bottom:.5em}}@media print{{body{{background:white;color:black}}article{{background:white;break-inside:avoid}}small,.muted,strong{{color:black}}}}
</style>
<main><div class="muted">NITROSTABILIZER · MONITORAMENTO LOCAL</div>
<h1>Relatório da sessão</h1><p><strong>{escape(game or 'Sistema geral')}</strong> · {len(rows)} amostras · {duration/60:.1f} min entre a primeira e a última</p>
<p class="muted">{escape(str(rows[0][1]['timestamp']))} a {escape(str(rows[-1][1]['timestamp']))} · Alimentação: {ac_count} na tomada / {battery_count} na bateria</p>
<h2>O que merece atenção</h2><ul>{alerts}</ul>
<h2>FPS e tempo por quadro</h2><article>{fps_summary}</article>
<h2>Componentes durante a sessão</h2><section>{''.join(metrics)}</section>
<h2>Como interpretar</h2><p class="muted">Sensores do sistema, não do jogo, exceto RAM residente do processo selecionado. Gráficos por ordem das amostras com escala própria; o FPS importado não está sincronizado quadro a quadro com sensores. Alertas são hipóteses, não prova de gargalo. A leitura de temperatura é da GPU, não da CPU. Ventoinhas e latência de rede não são medidas.</p>
</main></html>"""
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.name + '.tmp')
    temporary.write_text(html, encoding='utf-8')
    temporary.replace(output)
    return output


def main():
    parser = argparse.ArgumentParser(description='Gera relatório HTML local de uma sessão Nitro.')
    parser.add_argument('session')
    parser.add_argument('--presentmon')
    parser.add_argument('--process')
    parser.add_argument('--fps', type=int, default=60)
    parser.add_argument('--output')
    args = parser.parse_args()
    try:
        print(generate(args.session, frames=args.presentmon, process=args.process,
                       fps_goal=args.fps, output=args.output))
    except (OSError, UnicodeError, ValueError, csv.Error) as error:
        parser.exit(1, f'Erro: {error}\n')


if __name__ == '__main__':
    main()
