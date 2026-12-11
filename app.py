"""Windows 11 monitor. No admin, no forced process termination or registry tweaks."""
import csv, ctypes, os, queue, shutil, subprocess, threading, time, tkinter as tk
from ctypes import wintypes as wt
from pathlib import Path
from tkinter import ttk, messagebox, filedialog
import psutil
from core import Sample, diagnose, ADVICE, ALLOW, may_close, parse_nvidia, table_order
from calibration_ui import open_calibrator
from session_report import generate, rate

class Perf(ctypes.Structure):
    _fields_=[('cb',wt.DWORD)]+[(n,ctypes.c_size_t) for n in ('CommitTotal','CommitLimit','CommitPeak','PhysicalTotal','PhysicalAvailable','SystemCache','KernelTotal','KernelPaged','KernelNonpaged','PageSize')]+[(n,wt.DWORD) for n in ('HandleCount','ProcessCount','ThreadCount')]

def commit_pct():
    p=Perf(); p.cb=ctypes.sizeof(p)
    f=ctypes.windll.psapi.GetPerformanceInfo
    f.argtypes=[ctypes.POINTER(Perf),wt.DWORD]; f.restype=wt.BOOL
    if f(ctypes.byref(p),p.cb) and p.CommitLimit: return p.CommitTotal/p.CommitLimit*100
    return None

def session(pid):
    n=wt.DWORD(); f=ctypes.windll.kernel32.ProcessIdToSessionId
    f.argtypes=[wt.DWORD,ctypes.POINTER(wt.DWORD)]; f.restype=wt.BOOL
    return n.value if f(pid,ctypes.byref(n)) else None

def close_windows(pid, expected):
    # Revalidate identity just before each nonblocking WM_CLOSE; never terminate.
    u=ctypes.windll.user32; result=0
    cbtype=ctypes.WINFUNCTYPE(wt.BOOL,wt.HWND,wt.LPARAM)
    u.GetWindowThreadProcessId.argtypes=[wt.HWND,ctypes.POINTER(wt.DWORD)]
    u.IsWindowVisible.argtypes=[wt.HWND]; u.IsWindowVisible.restype=wt.BOOL
    u.PostMessageW.argtypes=[wt.HWND,wt.UINT,wt.WPARAM,wt.LPARAM]; u.PostMessageW.restype=wt.BOOL
    def visit(hwnd,lparam):
        nonlocal result
        owner=wt.DWORD(); u.GetWindowThreadProcessId(hwnd,ctypes.byref(owner))
        if owner.value==pid and u.IsWindowVisible(hwnd):
            try:
                p=psutil.Process(pid)
                if p.create_time()==expected and u.PostMessageW(hwnd,0x10,0,0): result+=1
            except psutil.Error: pass
        return True
    cb=cbtype(visit); u.EnumWindows.argtypes=[cbtype,wt.LPARAM]; u.EnumWindows.restype=wt.BOOL
    u.EnumWindows(cb,0); return result

def nvidia():
    candidates=[Path(os.environ.get('SystemRoot','C:/Windows'))/'System32/nvidia-smi.exe',Path(os.environ.get('ProgramFiles','C:/Program Files'))/'NVIDIA Corporation/NVSMI/nvidia-smi.exe']
    exe=next((str(x) for x in candidates if x.is_file()),None)
    if not exe: return None,None,None
    try:
        proc=subprocess.run([exe,'--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu','--format=csv,noheader,nounits'],capture_output=True,text=True,timeout=2,creationflags=subprocess.CREATE_NO_WINDOW,check=True)
        return parse_nvidia(proc.stdout)
    except (OSError,subprocess.SubprocessError): pass
    return None,None,None

def collect(use_gpu):
    m=psutil.virtual_memory(); b=psutil.sensors_battery(); cores=psutil.cpu_percent(percpu=True)
    gpu,vram,temp=nvidia() if use_gpu else (None,None,None)
    try: commit=commit_pct()
    except OSError: commit=None
    disk=shutil.disk_usage(os.environ.get('SystemDrive','C:')+'\\').free/1024**3
    s=Sample(m.available/1024**2,commit,max(cores,default=None),gpu,vram,temp,disk,b.power_plugged if b else None)
    me=psutil.Process(); user=me.username().casefold(); own_session=session(os.getpid()); rows=[]
    for p in psutil.process_iter(['pid','name','username','create_time','memory_info']):
        try:
            d=p.info
            if not d['username'] or d['username'].casefold()!=user or d['memory_info'] is None: continue
            rows.append((d['pid'],d['name'] or '',d['create_time'],d['memory_info'].rss/1024**2))
        except (psutil.Error,AttributeError,TypeError): continue
    try:
        counters = psutil.disk_io_counters()
        disk_io = (counters.read_bytes, counters.write_bytes) if counters else None
    except (OSError, RuntimeError, psutil.Error):
        disk_io = None
    return s,m.total/1024**2,sorted(rows,key=lambda r:r[3],reverse=True),own_session,(sum(cores)/len(cores) if cores else None, disk_io, time.monotonic())

class App:
    def __init__(self,mode):
        self.mode=mode; self.root=tk.Tk(); self.root.title('Nitro '+mode+' 3.0 | Acer Nitro V15'); self.root.geometry('900x770'); self.root.minsize(760,700)
        self.root.configure(bg='#191c22'); self.stop=threading.Event(); self.q=queue.Queue(maxsize=1); self.use_gpu=threading.Event(); self.record=False; self.baseline=None; self.rows=[]; self.protected=None; self.last=None; self.log=None; self.disk_baseline=None; self.game_name=None; self.last_report=None
        self.style_dark()
        self.dir=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/('Nitro'+mode); self.dir.mkdir(parents=True,exist_ok=True)
        self.head=tk.Label(self.root,text='NITRO / '+mode.upper(),font=('Segoe UI',21,'bold'),bg='#191c22',fg='#ff6464'); self.head.pack(pady=(12,4))
        ttk.Label(self.root,text='Perfil 8 GB: pressão de memória e comparação antes/depois' if mode=='RAMControl' else 'Perfil RTX 4050: diagnóstico geral, sessão e telemetria').pack()
        self.metrics=tk.Label(self.root,text='Coletando dados…',font=('Segoe UI',12),bg='#191c22',fg='white',justify='left'); self.metrics.pack(pady=8)
        bar=ttk.Frame(self.root); bar.pack(fill='x',padx=14)
        self.gpu=tk.BooleanVar(value=False); ttk.Checkbutton(bar,text='Consultar RTX 4050 (pode acordar GPU)',variable=self.gpu,command=self.toggle_gpu).pack(side='left')
        ttk.Button(bar,text='Abrir Modo de Jogo',command=lambda:self.open_settings('ms-settings:gaming-gamemode')).pack(side='right')
        if mode=='Stabilizer': ttk.Button(bar,text='Gráficos / GPU',command=lambda:self.open_settings('ms-settings:display-advancedgraphics')).pack(side='right')
        if mode=='Stabilizer': ttk.Button(bar,text='Calibrar jogo',command=lambda:open_calibrator(self.root,self.dir)).pack(side='right',padx=5)
        if mode=='Stabilizer':
            ttk.Button(bar,text='Painel de canto',command=self.open_corner).pack(side='left',padx=8)

        self.delta=ttk.Label(self.root,text='RAM antes/depois: aguardando sessão'); self.delta.pack()
        self.status=tk.StringVar(value='Nenhum ajuste aplicado.'); ttk.Label(self.root,textvariable=self.status,wraplength=750).pack(fill='x',padx=14,pady=5)
        self.warn=tk.Label(self.root,text='',bg='#191c22',fg='#ffcc80',wraplength=760,justify='left'); self.warn.pack(fill='x',padx=14)
        ttk.Label(self.root,text='Processos da sua conta • RAM residente por processo (não somar) • selecionou um processo? a lista para de reordenar').pack(anchor='w',padx=14)
        self.table=ttk.Treeview(self.root,columns=('name','pid','ram'),show='headings',selectmode='browse',height=6)
        for c,t,w in [('name','Processo',300),('pid','PID',90),('ram','RAM (MiB)',100)]: self.table.heading(c,text=t); self.table.column(c,width=w)
        self.table.pack(fill='both',expand=True,padx=14,pady=4)
        actions=ttk.Frame(self.root); actions.pack(fill='x',padx=14)
        ttk.Button(actions,text='Proteger processo do jogo selecionado',command=self.protect).pack(side='left'); ttk.Button(actions,text='Abrir relatórios',command=lambda:os.startfile(str(self.dir))).pack(side='right')
        apps=ttk.LabelFrame(self.root,text='Apps autorizados a fechar normalmente ao ativar modo Gamer'); apps.pack(fill='x',padx=14,pady=6)
        self.choices={}
        for i,name in enumerate(sorted(ALLOW)):
            v=tk.BooleanVar(value=False); self.choices[name]=v; ttk.Checkbutton(apps,text=name.removesuffix('.exe'),variable=v).grid(row=i//5,column=i%5,sticky='w',padx=5)
        bottom=ttk.Frame(self.root); bottom.pack(fill='x',padx=14,pady=8)
        self.start=ttk.Button(bottom,text='Ativar modo Gamer / registrar',command=self.activate); self.start.pack(side='left')
        self.end=ttk.Button(bottom,text='Encerrar sessão',command=self.deactivate,state='disabled'); self.end.pack(side='left',padx=8)
        ttk.Label(bottom,text='Sem encerramento forçado • sem limpeza de cache').pack(side='right')
        monitor=ttk.Frame(self.root); monitor.pack(fill='x',padx=14,pady=(0,9))
        self.observe=ttk.Button(monitor,text='Iniciar monitoramento (só leitura)',command=lambda:self.activate(True)); self.observe.pack(side='left')
        self.report_button=ttk.Button(monitor,text='Abrir último relatório',command=self.show_report,state='disabled'); self.report_button.pack(side='left',padx=8)
        ttk.Button(monitor,text='Gerar relatório de CSV…',command=self.offline_report).pack(side='left')
        self.root.protocol('WM_DELETE_WINDOW',self.shutdown); threading.Thread(target=self.worker,daemon=True).start(); self.poll_id=self.root.after(250,self.poll)
    def open_corner(self):
        import subprocess, sys
        try:
            subprocess.Popen([sys.executable,str(Path(__file__).with_name('canto.py'))])
        except OSError as error:
            self.status.set(str(error))

    def style_dark(self):
        bg,fg,panel,line,accent='#191c22','#e8ecf2','#232833','#3a4354','#ff6464'
        st=ttk.Style(self.root)
        try: st.theme_use('clam')
        except tk.TclError: return
        st.configure('.',background=bg,foreground=fg,fieldbackground=panel,bordercolor=line,lightcolor=bg,darkcolor=bg,font=('Segoe UI',9))
        st.configure('TButton',background='#2c3340',foreground=fg,padding=(10,4))
        st.map('TButton',background=[('disabled','#20242c'),('active','#3a4354')],foreground=[('disabled','#6b7380')])
        st.configure('TCheckbutton',background=bg,foreground=fg,indicatorbackground=panel,indicatorforeground=fg)
        st.map('TCheckbutton',background=[('active',bg)],indicatorbackground=[('selected',accent),('!selected',panel)])
        st.configure('TLabelframe',background=bg,bordercolor=line); st.configure('TLabelframe.Label',background=bg,foreground='#ffcc80')
        st.configure('Treeview',background=panel,fieldbackground=panel,foreground=fg,rowheight=22,bordercolor=line)
        st.configure('Treeview.Heading',background='#2c3340',foreground=fg,relief='flat'); st.map('Treeview.Heading',background=[('active','#3a4354')])
        st.map('Treeview',background=[('selected',accent)],foreground=[('selected','#111111')])
    def open_settings(self,uri):
        try: os.startfile(uri)
        except OSError as e: self.status.set('Não abriu configurações: '+str(e))
    def toggle_gpu(self): self.use_gpu.set() if self.gpu.get() else self.use_gpu.clear()
    def worker(self):
        psutil.cpu_percent(percpu=True)
        while not self.stop.wait(3):
            try: item=collect(self.use_gpu.is_set())
            except Exception as e: item=str(e)
            try: self.q.get_nowait()
            except queue.Empty: pass
            try: self.q.put_nowait(item)
            except queue.Full: pass
    def protect(self):
        if self.record: self.status.set('Encerre a sessão antes de trocar o jogo protegido.'); return
        selected=self.table.selection()
        if not selected: self.status.set('Clique no processo do jogo na lista e depois em Proteger.'); return
        pid=int(selected[0]); row=next((x for x in self.rows if x[0]==pid),None)
        if row: self.protected=(row[0],row[2]); self.status.set('Jogo protegido: '+row[1]+' (PID '+str(pid)+')')
        else: self.status.set('Esse processo já fechou. Selecione de novo.')
    def activate(self, only_monitor=False):
        if self.record: return
        if self.last is None: messagebox.showinfo('Aguarde','Ainda estou fazendo a primeira leitura (uns 3 segundos). Tente de novo.'); return
        chosen=set() if only_monitor else {n for n,v in self.choices.items() if v.get()}
        if chosen and not self.protected: messagebox.showinfo('Proteção','Selecione o processo do jogo e clique em Proteger antes de fechar apps.'); return
        if self.protected:
            try:
                if psutil.Process(self.protected[0]).create_time()!=self.protected[1]: raise RuntimeError('PID reutilizado')
            except (psutil.Error,RuntimeError): self.protected=None; messagebox.showwarning('Jogo','Selecione novamente o processo do jogo.'); return
        if chosen and not messagebox.askyesno('Confirmar','Salve documentos e encerre chamadas.\n\nNavegadores fecham TODAS as janelas abertas (as abas costumam poder ser restauradas). Discord, Spotify e parecidos podem só ir para a bandeja e liberar pouca RAM.\n\nSolicitar fechamento normal dos apps marcados? Eles não serão reabertos automaticamente.'): return
        self.baseline=self.last.ram if self.last else None
        count=0
        if chosen:
            me=psutil.Process(); myuser=me.username().casefold(); mysession=session(me.pid)
        for pid,name,created,ram in (self.rows if chosen else ()):
            if name.casefold() not in chosen: continue
            try:
                p=psutil.Process(pid); sess=session(pid)
                if may_close(p.name(),chosen,p.username().casefold()==myuser,mysession is not None and sess==mysession,p.create_time()==created,self.protected is not None and pid==self.protected[0],pid==me.pid): count+=close_windows(pid,created)
            except (psutil.Error,OSError): continue
        self.log=self.dir/('session_'+time.strftime('%Y%m%d_%H%M%S')+'_'+str(time.time_ns())+'.csv')
        self.disk_baseline=None
        self.game_name=next((r[1] for r in self.rows if self.protected and (r[0],r[2])==self.protected),None)
        self.record=True; self.start.configure(state='disabled'); self.observe.configure(state='disabled'); self.end.configure(state='normal')
        self.status.set('Monitoramento ativo, sem fechar aplicativos.' if only_monitor else f'Sessão ativa. {count} pedidos de fechamento.')
    def deactivate(self):
        self.record=False; self.start.configure(state='normal'); self.observe.configure(state='normal'); self.end.configure(state='disabled')
        if not self.log or not self.log.exists():
            self.status.set('Sessão sem amostras. Tente monitorar por alguns segundos.')
            return
        try:
            self.last_report=generate(self.log)
            self.report_button.configure(state='normal')
            self.status.set('Relatório HTML salvo. Clique em Abrir último relatório.')
        except (OSError, UnicodeError, ValueError, csv.Error) as error:
            self.status.set(f'CSV mantido; não foi possível gerar HTML: {error}')
    def show_report(self):
        if not self.last_report: return
        try: os.startfile(str(self.last_report))
        except OSError as error: self.status.set(f'Não foi possível abrir o relatório: {error}')
    def offline_report(self):
        log=filedialog.askopenfilename(parent=self.root,title='Selecione o CSV da sessão Nitro',initialdir=self.dir,filetypes=[('CSV','*.csv')])
        if not log: return
        frames=None
        if messagebox.askyesno('Anexar FPS','Quer anexar o CSV do PresentMon da mesma sessão?',parent=self.root):
            frames=filedialog.askopenfilename(parent=self.root,title='Selecione a captura PresentMon',filetypes=[('CSV','*.csv')])
            if not frames: return
        try:
            target=Path(log).with_name(Path(log).stem+'_com_fps.html') if frames else None
            self.last_report=generate(log,frames=frames,output=target)
            self.report_button.configure(state='normal')
            self.show_report()
        except (OSError, UnicodeError, ValueError, csv.Error) as error:
            messagebox.showerror('Relatório',str(error),parent=self.root)
    def poll(self):
        try: item=self.q.get_nowait()
        except queue.Empty: item=None
        if isinstance(item,str): self.status.set('Falha de coleta: '+item)
        elif item is not None:
            s,total,rows,_,(cpu_total,disk_io,tick)=item; self.rows=rows; self.last=s
            def fmt(x,unit='%'): return 'N/D' if x is None else f'{x:.0f}{unit}'
            self.metrics.configure(text=f'RAM disponível: {fmt(s.ram," MiB")} / {total:.0f} MiB   |   Commit: {fmt(s.commit)}\nCPU pico lógico: {fmt(s.cpu)}   |   GPU: {fmt(s.gpu)}   |   VRAM: {fmt(s.vram)}   |   GPU: {fmt(s.temp," °C")}\nSSD livre: {fmt(s.disk," GiB")}   |   Tomada: {"Sim" if s.ac is True else "Não" if s.ac is False else "N/D"}')
            if self.record and self.baseline is not None and s.ram is not None:
                self.delta.configure(text=f'RAM disponível antes: {self.baseline:.0f} MiB | agora: {s.ram:.0f} MiB | diferença: {s.ram-self.baseline:+.0f} MiB (não é ganho causal)')
            if self.record and self.mode=='Stabilizer' and self.protected:
                try:
                    if psutil.Process(self.protected[0]).create_time()!=self.protected[1]: raise psutil.NoSuchProcess(self.protected[0])
                except psutil.NoSuchProcess: self.deactivate(); self.protected=None
                except psutil.Error: pass
            alerts=diagnose(s); keys=sorted(alerts,key=alerts.get,reverse=True)
            self.warn.configure(text='\n'.join(k+': '+ADVICE[k] for k in keys[:3]) if keys else 'Sem alertas nas métricas disponíveis; dados ausentes não significam normalidade.')
            # Preserve selection by PID; exact creation time rechecked before action.
            self.refresh_table(rows)
            if self.record:
                try:
                    new=not self.log.exists()
                    with self.log.open('a',newline='',encoding='utf-8') as f:
                        w=csv.writer(f)
                        if new: w.writerow(['timestamp','available_mib','commit_pct','cpu_peak_pct','gpu_pct','vram_pct','gpu_temp_c','ssd_free_gib','ac','alerts','cpu_total_pct','ram_used_pct','game','game_rss_mib','disk_read_mibs','disk_write_mibs'])
                        previous,last_tick=self.disk_baseline or (None,tick)
                        read,write=rate(previous,disk_io,tick-last_tick)
                        self.disk_baseline=(disk_io,tick)
                        rss=next((r[3] for r in rows if self.protected and (r[0],r[2])==self.protected),None)
                        ram_used=100*(1-s.ram/total) if total>0 and s.ram is not None else None
                        w.writerow([time.strftime('%Y-%m-%dT%H:%M:%S'),s.ram,s.commit,s.cpu,s.gpu,s.vram,s.temp,s.disk,s.ac,';'.join(keys),cpu_total,ram_used,self.game_name,rss,read,write])
                except OSError as e: self.deactivate(); self.status.set('Não foi possível salvar CSV: '+str(e))
        self.poll_id=self.root.after(250,self.poll)
    def refresh_table(self,rows):
        # Atualiza no lugar: a linha selecionada não pula enquanto o usuário escolhe o jogo.
        current=list(self.table.get_children()); data={str(r[0]):r for r in rows}
        order=table_order(current,rows,bool(self.table.selection())); wanted=set(order)
        for iid in current:
            if iid not in wanted: self.table.delete(iid)
        for pos,iid in enumerate(order):
            pid,name,created,ram=data[iid]; values=(name,pid,f'{ram:.0f}')
            if self.table.exists(iid): self.table.item(iid,values=values); self.table.move(iid,'',pos)
            else: self.table.insert('',pos,iid=iid,values=values)
    def shutdown(self):
        self.stop.set()
        try: self.root.after_cancel(self.poll_id)
        except (AttributeError,tk.TclError): pass
        if self.record:
            self.deactivate()
        self.root.destroy()
    def run(self): self.root.mainloop()

def main(mode):
    if os.name!='nt': raise SystemExit('Aplicativo destinado ao Windows 11.')
    App(mode).run()
