"""Tkinter front end for the offline, read-only calibration workflow."""
import csv
import json
import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from calibration import compare, read_capture, read_telemetry


def open_calibrator(parent, directory):
    win = tk.Toplevel(parent)
    win.title('Calibrador por jogo | NitroStabilizer')
    win.geometry('860x720')
    win.minsize(670, 630)
    win.columnconfigure(1, weight=1)
    win.rowconfigure(10, weight=1)
    win.rowconfigure(11, weight=2)

    def entry(row, label, default='', file=False):
        ttk.Label(win, text=label).grid(row=row, column=0, sticky='w', padx=10, pady=3)
        var = tk.StringVar(value=default)
        ttk.Entry(win, textvariable=var).grid(row=row, column=1, sticky='ew', padx=5)
        if file:
            def browse():
                value = filedialog.askopenfilename(parent=win, filetypes=[('CSV', '*.csv')])
                if value:
                    var.set(value)
            ttk.Button(win, text='Abrir CSV', command=browse).grid(row=row, column=2, padx=10)
        return var

    before = entry(0, 'PresentMon A', file=True)
    after = entry(1, 'PresentMon B', file=True)
    log = entry(2, 'Sessão Nitro de B (opcional)', file=True)
    process = entry(3, 'Executável (opcional)')
    fps = entry(4, 'Meta de FPS', '60')
    ram = entry(5, 'RAM instalada (GiB)', '8')
    disk = entry(6, 'Latência do SSD do jogo em B (ms, opcional)')
    setting = entry(7, 'Ajuste testado em B (ex.: limite de 60 FPS)')
    ttk.Label(win, text='Use o mesmo trecho, na tomada, e mude só um ajuste entre A e B.\n'
                       'O calibrador compara os arquivos, sem aplicar configurações.',
              justify='left').grid(row=8, column=0, columnspan=3, sticky='w', padx=10, pady=5)

    controls = ttk.Frame(win)
    controls.grid(row=9, column=0, columnspan=3, sticky='ew', padx=10)
    kind = tk.StringVar(value='Silencioso')
    status = tk.StringVar(value='')
    canvas = tk.Canvas(win, bg='#15191f', height=145, highlightthickness=0)
    canvas.grid(row=10, column=0, columnspan=3, sticky='nsew', padx=10, pady=5)
    output = tk.Text(win, height=8, wrap='word', state='disabled')
    output.grid(row=11, column=0, columnspan=3, sticky='nsew', padx=10, pady=(0, 5))
    ttk.Label(win, textvariable=status, wraplength=650).grid(row=12, column=0, columnspan=3, sticky='w', padx=10)
    mailbox = queue.Queue()
    current = None
    timer = None

    def redraw(_event=None):
        canvas.delete('all')
        if not current:
            return
        a, b, report, _ = current
        width, height = canvas.winfo_width(), canvas.winfo_height()
        # One maximum per bucket preserves spikes, unlike naive downsampling.
        scale = max(max(a.frames), max(b.frames), report['after']['hitch_ms'])
        canvas.create_text(8, 7, text=f'Tempo por quadro (ms) | pico: {scale:.1f} | azul A / laranja B',
                           fill='white', anchor='nw')
        plot_bottom = height - 10
        plot_height = max(1, height - 36)
        budget_y = plot_bottom - report['after']['hitch_ms'] / scale * plot_height
        canvas.create_line(8, budget_y, width - 8, budget_y, fill='#777', dash=(4, 3))
        for capture, color in ((a, '#72aefe'), (b, '#ff9a55')):
            count = len(capture.frames)
            bins = min(320, count, max(2, width - 16))
            points = []
            for i in range(bins):
                peak = max(capture.frames[i * count // bins:(i + 1) * count // bins])
                points.extend((8 + i * (width - 16) / (bins - 1),
                               plot_bottom - peak / scale * plot_height))
            canvas.create_line(*points, fill=color)

    def display(a, b, report, label):
        nonlocal current
        current = a, b, report, label
        redraw()
        lines = []
        for tag, key in [('A', 'before'), ('B', 'after')]:
            m = report[key]
            lines.append(f'{tag}: {m["fps"]:.1f} FPS médios · P99 {m["p99_ms"]:.2f} ms · '
                         f'{m["hitch_pct"]:.2f}% acima de {m["hitch_ms"]:.1f} ms · {m["duration_s"]:.1f} s')
        lines.append(f'B − A: {report["delta_p99_ms"]:+.2f} ms no P99; '
                     f'{report["delta_hitch_pp"]:+.2f} p.p. em quadros lentos. Menor é melhor.')
        lines.append('Não prova causa nem mede ruído. Confirme se as duas capturas usaram o mesmo trecho.')
        if report['suspects']:
            lines.append('Hipóteses para B (telemetria sem sincronização quadro a quadro):')
            lines.extend(f'• {s["title"]}: {s["action"]}' for s in report['suspects'])
        else:
            lines.append('Sem hipótese sustentada por estes dados; sensores ausentes não significam normalidade.')
        output.configure(state='normal')
        output.delete('1.0', 'end')
        output.insert('1.0', '\n'.join(lines))
        output.configure(state='disabled')
        save_button.configure(state='normal')
        status.set(f'Comparação pronta para {report["game"]}.')

    def poll():
        nonlocal timer
        timer = None
        try:
            data = mailbox.get_nowait()
        except queue.Empty:
            timer = win.after(100, poll)
            return
        analyse_button.configure(state='normal')
        if isinstance(data, Exception):
            status.set('Não foi possível concluir a comparação.')
            messagebox.showerror('Calibrador', str(data), parent=win)
        else:
            display(*data)

    def analyse():
        nonlocal current, timer
        current = None
        redraw()
        output.configure(state='normal')
        output.delete('1.0', 'end')
        output.configure(state='disabled')
        save_button.configure(state='disabled')
        a_path, b_path, log_path, name, target, size, latency, label = [
            v.get().strip() for v in (before, after, log, process, fps, ram, disk, setting)]
        if not a_path or not b_path or Path(a_path).resolve() == Path(b_path).resolve():
            status.set('Selecione dois arquivos CSV diferentes.')
            return
        analyse_button.configure(state='disabled')
        status.set('Lendo capturas…')
        def job():
            try:
                sensors = read_telemetry(log_path, float(size)) if log_path else {}
                if latency:
                    value = float(latency.replace(',', '.'))
                    if not 0 <= value <= 1e6:
                        raise ValueError('Latência de disco inválida.')
                    sensors['disk_ms'] = value
                a, b = (read_capture(p, name) for p in (a_path, b_path))
                mailbox.put((a, b, compare(a, b, int(target), sensors), label))
            except (OSError, UnicodeError, ValueError, csv.Error) as error:
                mailbox.put(error)
        threading.Thread(target=job, daemon=True).start()
        timer = win.after(100, poll)

    def save():
        if not current:
            return
        _, _, report, label = current
        if not label:
            status.set('Descreva o ajuste B no campo correspondente e clique em Comparar novamente.')
            return
        path = filedialog.asksaveasfilename(parent=win, initialdir=directory,
                    initialfile=f'perfil-{kind.get().lower()}.json', defaultextension='.json',
                    filetypes=[('Perfil JSON', '*.json')])
        if path:
            try:
                Path(path).write_text(json.dumps(dict(version=1, profile=kind.get(), setting_B=label,
                    comparison=report), ensure_ascii=False, indent=2), encoding='utf-8')
                status.set('Perfil salvo como referência; nenhum ajuste foi aplicado.')
            except OSError as error:
                messagebox.showerror('Calibrador', str(error), parent=win)

    analyse_button = ttk.Button(controls, text='Comparar A/B', command=analyse)
    analyse_button.pack(side='left')
    save_button = ttk.Button(controls, text='Salvar perfil B', state='disabled', command=save)
    save_button.pack(side='right')
    ttk.Combobox(controls, textvariable=kind, values=['Silencioso', 'Desempenho'],
                 state='readonly', width=15).pack(side='right', padx=6)
    def close():
        if timer is not None:
            win.after_cancel(timer)
        win.destroy()

    win.protocol('WM_DELETE_WINDOW', close)
    canvas.bind('<Configure>', redraw)
