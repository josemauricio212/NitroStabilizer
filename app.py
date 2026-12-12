"""Windows 11 monitor. No admin, no forced process termination or registry tweaks."""
import csv, ctypes, os, queue, shutil, subprocess, threading, time, tkinter as tk
from ctypes import wintypes as wt
from pathlib import Path
from tkinter import ttk, messagebox
import nitro_theme as brand
import psutil
from core import Sample, diagnose, ADVICE, ALLOW, may_close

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
        for line in csv.reader(proc.stdout.splitlines()):
            if len(line)!=5 or '4050' not in line[0]: continue
            def val(s):
                try: return float(s.strip())
                except ValueError: return None
            gpu,used,total,temp=map(val,line[1:]); return gpu,used/total*100 if used is not None and total and total>0 else None,temp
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
    return s,m.total/1024**2,sorted(rows,key=lambda r:r[3],reverse=True),own_session

class App:
    def __init__(self,mode):
        self.mode=mode; self.root=tk.Tk(); self.root.title('Nitro'+mode+' 2.0 | Monitor local'); self.root.geometry('960x780'); self.root.minsize(820,650)
        brand.configure(self.root); self.stop=threading.Event(); self.q=queue.Queue(maxsize=1); self.use_gpu=threading.Event(); self.record=False; self.baseline=None; self.rows=[]; self.protected=None; self.last=None; self.log=None
        self.dir=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/('Nitro'+mode); self.dir.mkdir(parents=True,exist_ok=True)
        header=ttk.Frame(self.root); header.pack(fill='x',padx=14,pady=(12,4))
        self.head=tk.Label(header,text='Nitro'+mode,font=('Segoe UI',23,'bold'),bg=brand.BG,fg=brand.TEXT); self.head.pack(side='left')
        ttk.Label(header,text=' /  MONITOR LOCAL',style='Muted.TLabel').pack(side='left',padx=12)
        tk.Frame(self.root,bg=brand.RED,height=2).pack(fill='x',padx=14,pady=(0,8))
        ttk.Label(self.root,text='Perfil 8 GB: pressão de memória e comparação antes/depois' if mode=='RAMControl' else 'Perfil RTX 4050: diagnóstico geral, sessão e telemetria').pack()
        cards=ttk.Frame(self.root); cards.pack(fill='x',padx=14,pady=8)
        self.metric_cards={}
        for i,(key,label) in enumerate([('ram','RAM disponível'),('commit','Commit'),('cpu','CPU pico lógico'),('gpu','GPU'),('vram','VRAM'),('temp','GPU °C'),('disk','Disco livre'),('power','Energia')]):
            cards.columnconfigure(i%4,weight=1,uniform='metrics')
            cell=tk.Frame(cards,bg=brand.PANEL,highlightthickness=1,highlightbackground=brand.BORDER)
            cell.grid(row=i//4,column=i%4,sticky='nsew',padx=3,pady=3)
            tk.Label(cell,text=label,bg=brand.PANEL,fg=brand.MUTED,font=('Segoe UI',9)).pack(anchor='w',padx=10,pady=(5,0))
            value=tk.Label(cell,text='N/D',bg=brand.PANEL,fg=brand.TEXT,font=('Segoe UI',15,'bold'))
            value.pack(anchor='w',padx=10,pady=(0,5))
            self.metric_cards[key]=value
        bar=ttk.Frame(self.root); bar.pack(fill='x',padx=14)
        self.gpu=tk.BooleanVar(value=False); ttk.Checkbutton(bar,text='Consultar RTX 4050 (pode acordar GPU)',variable=self.gpu,command=self.toggle_gpu).pack(side='left')
        ttk.Button(bar,text='Abrir Modo de Jogo',command=lambda:self.open_settings('ms-settings:gaming-gamemode')).pack(side='right')
        if mode=='Stabilizer': ttk.Button(bar,text='Gráficos / GPU',command=lambda:self.open_settings('ms-settings:display-advancedgraphics')).pack(side='right')
        self.delta=ttk.Label(self.root,text='RAM antes/depois: aguardando sessão'); self.delta.pack()
        self.status=tk.StringVar(value='Nenhum ajuste aplicado.'); ttk.Label(self.root,textvariable=self.status,wraplength=750).pack(fill='x',padx=14,pady=5)
        self.warn=tk.Label(self.root,text='',bg=brand.BG,fg='#ffcc80',wraplength=760,justify='left'); self.warn.pack(fill='x',padx=14)
        ttk.Label(self.root,text='Processos da sua conta • RAM residente por processo (não somar como RAM total)').pack(anchor='w',padx=14)
        self.table=ttk.Treeview(self.root,columns=('name','pid','ram'),show='headings',selectmode='browse',height=8)
        for c,t,w in [('name','Processo',300),('pid','PID',90),('ram','RAM (MiB)',100)]: self.table.heading(c,text=t); self.table.column(c,width=w)
        self.table.pack(fill='both',expand=True,padx=14,pady=4)
        actions=ttk.Frame(self.root); actions.pack(fill='x',padx=14)
        ttk.Button(actions,text='Proteger processo do jogo selecionado',command=self.protect).pack(side='left'); ttk.Button(actions,text='Abrir relatórios',command=lambda:os.startfile(str(self.dir))).pack(side='right')
        apps=ttk.LabelFrame(self.root,text='Apps autorizados a fechar normalmente ao ativar modo Gamer'); apps.pack(fill='x',padx=14,pady=6)
        self.choices={}
        for i,name in enumerate(sorted(ALLOW)):
            v=tk.BooleanVar(value=False); self.choices[name]=v; ttk.Checkbutton(apps,text=name.removesuffix('.exe'),variable=v).grid(row=i//5,column=i%5,sticky='w',padx=5)
        bottom=ttk.Frame(self.root); bottom.pack(fill='x',padx=14,pady=8)
        self.start=ttk.Button(bottom,text='Ativar modo Gamer / registrar',style='Accent.TButton',command=self.activate); self.start.pack(side='left')
        self.end=ttk.Button(bottom,text='Encerrar sessão',command=self.deactivate,state='disabled'); self.end.pack(side='left',padx=8)
        ttk.Label(bottom,text='Sem encerramento forçado • sem limpeza de cache').pack(side='right')
        self.root.protocol('WM_DELETE_WINDOW',self.shutdown); threading.Thread(target=self.worker,daemon=True).start(); self.root.after(250,self.poll)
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
        if self.record: return
        selected=self.table.selection()
        if not selected: return
        pid=int(selected[0]); row=next((x for x in self.rows if x[0]==pid),None)
        if row: self.protected=(row[0],row[2]); self.status.set('Jogo protegido: '+row[1]+' (PID '+str(pid)+')')
    def activate(self):
        chosen={n for n,v in self.choices.items() if v.get()}
        if chosen and not self.protected: messagebox.showinfo('Proteção','Selecione o processo do jogo e clique em Proteger antes de fechar apps.'); return
        if self.protected:
            try:
                if psutil.Process(self.protected[0]).create_time()!=self.protected[1]: raise RuntimeError('PID reutilizado')
            except (psutil.Error,RuntimeError): self.protected=None; messagebox.showwarning('Jogo','Selecione novamente o processo do jogo.'); return
        if chosen and not messagebox.askyesno('Confirmar','Salve documentos e encerre chamadas. Solicitar fechamento normal dos apps marcados? Apps não serão reabertos automaticamente.'): return
        self.baseline=self.last.ram if self.last else None
        count=0; me=psutil.Process(); myuser=me.username().casefold(); mysession=session(me.pid)
        for pid,name,created,ram in self.rows:
            if name.casefold() not in chosen: continue
            try:
                p=psutil.Process(pid); sess=session(pid)
                if may_close(p.name(),chosen,p.username().casefold()==myuser,mysession is not None and sess==mysession,p.create_time()==created,self.protected is not None and pid==self.protected[0],pid==me.pid): count+=close_windows(pid,created)
            except (psutil.Error,OSError): continue
        self.log=self.dir/('session_'+time.strftime('%Y%m%d_%H%M%S')+'_'+str(time.time_ns())+'.csv')
        self.record=True; self.start.configure(state='disabled'); self.end.configure(state='normal'); self.status.set(f'Sessão ativa. {count} pedidos de fechamento; confira apps na bandeja.')
    def deactivate(self):
        self.record=False; self.start.configure(state='normal'); self.end.configure(state='disabled'); self.status.set('Sessão encerrada. Nenhum ajuste persistente; reabra apps manualmente.')
    def poll(self):
        try: item=self.q.get_nowait()
        except queue.Empty: item=None
        if isinstance(item,str): self.status.set('Falha de coleta: '+item)
        elif item is not None:
            s,total,rows,_=item; self.rows=rows; self.last=s
            def fmt(x,unit='%'): return 'N/D' if x is None else f'{x:.0f}{unit}'
            values={'ram':fmt(s.ram/1024 if s.ram is not None else None,' GiB'), 'commit':fmt(s.commit), 'cpu':fmt(s.cpu), 'gpu':fmt(s.gpu), 'vram':fmt(s.vram), 'temp':fmt(s.temp,' °C'), 'disk':fmt(s.disk,' GiB'), 'power':'Tomada' if s.ac is True else 'Bateria' if s.ac is False else 'N/D'}
            if s.ram is not None:
                values['ram']=f'{s.ram/1024:.1f} / {total/1024:.1f} GiB'
            for key,value in values.items(): self.metric_cards[key].configure(text=value)
            if self.record and self.baseline is not None and s.ram is not None:
                self.delta.configure(text=f'RAM disponível antes: {self.baseline:.0f} MiB | agora: {s.ram:.0f} MiB | diferença: {s.ram-self.baseline:+.0f} MiB (não é ganho causal)')
            if self.record and self.mode=='Stabilizer' and self.protected:
                try:
                    if psutil.Process(self.protected[0]).create_time()!=self.protected[1]: raise psutil.NoSuchProcess(self.protected[0])
                except psutil.NoSuchProcess: self.deactivate(); self.status.set('Jogo encerrado; sessão finalizada automaticamente.')
                except psutil.Error: pass
            alerts=diagnose(s); keys=sorted(alerts,key=alerts.get,reverse=True)
            self.warn.configure(text='\n'.join(k+': '+ADVICE[k] for k in keys[:3]) if keys else 'Sem alertas nas métricas disponíveis; dados ausentes não significam normalidade.')
            # Preserve selection by PID; exact creation time rechecked before action.
            selection=self.table.selection(); self.table.delete(*self.table.get_children())
            for pid,name,created,ram in rows[:60]: self.table.insert('', 'end',iid=str(pid),values=(name,pid,f'{ram:.0f}'))
            if selection and self.table.exists(selection[0]): self.table.selection_set(selection[0])
            if self.record:
                try:
                    new=not self.log.exists()
                    with self.log.open('a',newline='',encoding='utf-8') as f:
                        w=csv.writer(f)
                        if new: w.writerow(['timestamp','available_mib','commit_pct','cpu_peak_pct','gpu_pct','vram_pct','gpu_temp_c','ssd_free_gib','ac','alerts'])
                        w.writerow([time.strftime('%Y-%m-%dT%H:%M:%S'),s.ram,s.commit,s.cpu,s.gpu,s.vram,s.temp,s.disk,s.ac,';'.join(keys)])
                except OSError as e: self.deactivate(); self.status.set('Não foi possível salvar CSV: '+str(e))
        self.root.after(250,self.poll)
    def shutdown(self): self.stop.set(); self.root.destroy()
    def run(self): self.root.mainloop()

def main(mode):
    if os.name!='nt': raise SystemExit('Aplicativo destinado ao Windows 11.')
    App(mode).run()
