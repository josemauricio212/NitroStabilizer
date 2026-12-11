"""Painel mínimo de canto, sem injeção no jogo ou mudança de firmware."""
import argparse
import ctypes
from ctypes import wintypes
import msvcrt
import os
from pathlib import Path
from queue import Empty, Queue
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox

import psutil
from canto_power import BALANCED, SAVER, FocusGate, Journal, Lease, PowerCfg, PowerError

BG, FG, MUTED, ACCENT = '#111a28', '#edf5ff', '#a9becf', '#79e2cf'


def comparable(path):
    return os.path.normcase(os.path.normpath(path))


def foreground_path():
    user = ctypes.windll.user32
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    window=user.GetForegroundWindow()
    if not window:
        return None
    pid=wintypes.DWORD()
    user.GetWindowThreadProcessId(window,ctypes.byref(pid))
    if not pid.value:
        return None
    try:
        return comparable(psutil.Process(pid.value).exe())
    except (psutil.Error,OSError):
        return None


def state_folder():
    return Path(os.environ.get('LOCALAPPDATA') or Path.home())/'NitroStabilizer'/'Canto'


def lock_single(folder):
    folder.mkdir(parents=True,exist_ok=True)
    file=(folder/'painel.lock').open('a+b')
    try:
        if file.tell()==0:
            file.write(b'0')
            file.flush()
        file.seek(0)
        msvcrt.locking(file.fileno(),msvcrt.LK_NBLCK,1)
        return file
    except OSError:
        file.close()
        raise PowerError('Já existe um painel de canto ou não foi possível abrir o bloqueio.')


class Worker:
    def __init__(self,folder):
        self.actions,self.events=Queue(),Queue()
        self.journal=Journal(folder/'plano.json')
        self.history=folder/'historico.log'
        self.mode,self.game='Monitor',None
        self.gate=FocusGate()
        self.backend=None
        threading.Thread(target=self.run,daemon=True).start()

    def status(self,text):
        self.events.put(('status',self.mode,text))
        # Registra os estados/ajustes, não grava nomes de outras janelas ou métricas contínuas.
        if not text.startswith('Jogo selecionado:'):
            try:
                if self.history.is_file() and self.history.stat().st_size>=64*1024:
                    self.history.replace(self.history.with_suffix('.old.log'))
                with self.history.open('a',encoding='utf-8') as log:
                    stamp=time.strftime('%Y-%m-%d %H:%M:%S')
                    log.write(f'{stamp} · {self.mode} · {text}\n')
            except OSError:
                pass

    def run(self):
        try:
            self.backend=Lease(PowerCfg(),self.journal)
            if self.backend.restore():
                self.status('Plano anterior restaurado.')
            else:
                self.status('Somente monitoramento.')
        except (PowerError,OSError) as error:
            self.status(str(error))
        psutil.cpu_percent(interval=None)
        next_tick=time.monotonic()
        while True:
            try:
                command,arg=self.actions.get(timeout=max(0,next_tick-time.monotonic()))
                if self.command(command,arg):
                    return
            except Empty:
                pass
            now=time.monotonic()
            if now>=next_tick:
                self.tick(now)
                next_tick=time.monotonic()+1.5

    def command(self,command,arg):
        if command=='force-close':
            self.events.put(('closed',))
            return True
        try:
            if command=='game':
                if self.mode=='Automático':
                    self.monitor()
                self.game=comparable(arg)
                self.status('Jogo selecionado: '+Path(arg).name)
                return False
            if self.backend is None and command!='close' and arg!='Monitor':
                raise PowerError('Controle de energia indisponível nesta máquina.')
            if command=='close':
                self.monitor()
                self.events.put(('closed',))
                return True
            if command=='mode':
                self.monitor()
                if arg=='Automático':
                    if not self.game:
                        self.status('Selecione o executável do jogo primeiro.')
                        return False
                    if BALANCED not in self.backend.backend.available():
                        raise PowerError('Equilibrado não existe neste Windows. Nada foi mudado.')
                    self.mode=arg
                    self.status('Aguardando o jogo na tomada.')
                elif arg in ('Jogo','Silencioso'):
                    changed=self.backend.apply(BALANCED if arg=='Jogo' else SAVER)
                    self.mode=arg
                    self.status('Plano aplicado.' if changed else 'O plano já estava ativo.')
                else:
                    self.status('Somente monitoramento.')
        except (PowerError,OSError) as error:
            self.mode='Monitor'
            if command=='close':
                self.events.put(('close-error',str(error)))
            self.status(str(error))
        return False

    def monitor(self):
        self.mode='Monitor'
        self.gate=FocusGate()
        if self.backend:
            self.backend.restore()

    def tick(self,now):
        try:
            self.events.put(('metrics',psutil.cpu_percent(interval=None),psutil.virtual_memory().percent))
        except (psutil.Error,OSError):
            pass
        try:
            # Não disputa o plano de energia com o Windows nem com outro programa.
            if not self.backend or self.mode=='Monitor':
                return
            if self.backend.watched is not None:
                self.backend.check()
            if self.mode!='Automático':
                return
            battery=psutil.sensors_battery()
            plugged=bool(battery and battery.power_plugged is True)
            focused=plugged and self.game==foreground_path()
            change=self.gate.update(focused,plugged,now)
            if change is True:
                self.backend.apply(BALANCED)
                self.status('Jogo em foco: Equilibrado.')
            elif change is False:
                self.backend.restore()
                self.status('Plano anterior restaurado.')
        except (PowerError,OSError,psutil.Error) as error:
            try:
                self.monitor()
            except (PowerError,OSError):
                self.status('Não consegui restaurar o plano. Veja Opções de Energia.')
            else:
                self.status(str(error))


class Panel:
    def __init__(self,root,folder):
        self.root,self.folder=root,folder
        self.worker=Worker(folder)
        self.closing=False
        self.last_game=''
        self.status=tk.StringVar(value='Somente monitoramento.')
        self.mode=tk.StringVar(value='Monitor')
        self.metrics=tk.StringVar(value='CPU —  ·  RAM —')
        root.title('Nitro no canto')
        root.overrideredirect(True)
        root.attributes('-topmost',True)
        root.configure(bg=BG,highlightbackground='#365063',highlightthickness=1)
        shell=tk.Frame(root,bg=BG,padx=10,pady=6)
        shell.pack(fill='both',expand=True)
        line=tk.Frame(shell,bg=BG)
        line.pack(fill='x')
        title=tk.Label(line,text='NITRO',fg=ACCENT,bg=BG,font=('Segoe UI',9,'bold'),cursor='fleur')
        title.pack(side='left')
        title.bind('<ButtonPress-1>',self.drag_start)
        title.bind('<B1-Motion>',self.drag)
        tk.Label(line,textvariable=self.metrics,fg=FG,bg=BG,font=('Segoe UI',9)).pack(side='left',padx=9)
        tk.Button(line,text='×',command=self.close,fg=FG,bg=BG,bd=0,padx=5,pady=0).pack(side='right')
        self.options=tk.Menubutton(line,text='Opções ▾',fg=FG,bg='#253548',bd=0,padx=5,pady=1)
        self.options.pack(side='right',padx=(3,0))
        menu=tk.Menu(self.options,tearoff=False)
        self.options.configure(menu=menu)
        for mode in ('Monitor','Jogo','Silencioso'):
            menu.add_command(label=mode,command=lambda m=mode:self.request_mode(m))
        menu.add_separator()
        menu.add_command(label='Selecionar jogo (.exe)…',command=self.choose_game)
        menu.add_command(label='Ativar automático…',command=lambda:self.request_mode('Automático'))
        menu.add_separator()
        menu.add_command(label='Abrir histórico de ajustes',command=self.open_history)
        menu.add_command(label='Abrir NitroStabilizer completo',command=self.open_main)
        tk.Label(shell,textvariable=self.mode,bg=BG,fg=ACCENT,anchor='w',
                 font=('Segoe UI',8,'bold')).pack(fill='x')
        tk.Label(shell,textvariable=self.status,bg=BG,fg=MUTED,anchor='w',justify='left',
                 wraplength=275,font=('Segoe UI',8)).pack(fill='x')
        root.update_idletasks()
        rect=wintypes.RECT()
        ok=ctypes.windll.user32.SystemParametersInfoW(48,0,ctypes.byref(rect),0)
        right=rect.right if ok else root.winfo_screenwidth()
        top=rect.top if ok else 0
        root.geometry(f'310x90+{max(0,right-325)}+{max(0,top+16)}')
        root.bind('<Escape>',lambda _event:self.close())
        root.after(150,self.poll)

    def drag_start(self,event):
        self.offset=(event.x_root-self.root.winfo_x(),event.y_root-self.root.winfo_y())

    def drag(self,event):
        x,y=event.x_root-self.offset[0],event.y_root-self.offset[1]
        self.root.geometry(f'{x:+d}{y:+d}')

    def choose_game(self):
        if self.closing:
            return
        path=filedialog.askopenfilename(parent=self.root,title='Escolha o executável do jogo',
                                        filetypes=[('Executável Windows','*.exe')])
        if path and Path(path).suffix.casefold()=='.exe':
            self.last_game=path
            self.worker.actions.put(('game',path))

    def request_mode(self,mode):
        if self.closing: return
        if mode=='Automático':
            if not self.last_game:
                self.choose_game()
            if not self.last_game:
                return
            if not messagebox.askyesno('Modo automático',
                    'Na tomada, com o jogo em foco, usar o plano Equilibrado do Windows?\n\n'
                    'Ao sair do jogo, volta ao plano anterior. Não fecha apps e não mexe nas ventoinhas.',
                    parent=self.root):
                return
        self.worker.actions.put(('mode',mode))

    def open_history(self):
        try:
            os.startfile(str(self.folder/'historico.log'))
        except OSError as error:
            self.status.set('Não foi possível abrir o histórico: '+str(error))

    def open_main(self):
        if self.closing: return
        # Restaura o plano antes de passar para a interface completa.
        self.open_full=True
        self.close()

    def poll(self):
        try:
            while True:
                kind,*data=self.worker.events.get_nowait()
                if kind=='status':
                    self.mode.set(data[0]); self.status.set(data[1])
                elif kind=='metrics':
                    self.metrics.set(f'CPU {data[0]:.0f}%  ·  RAM {data[1]:.0f}%')
                elif kind=='closed':
                    if getattr(self,'open_full',False):
                        import subprocess,sys
                        try:
                            subprocess.Popen([sys.executable,str(Path(__file__).with_name('main.py'))])
                        except OSError as error:
                            messagebox.showerror('Nitro no canto',str(error),parent=self.root)
                    self.root.destroy()
                    return
                elif kind=='close-error':
                    self.closing=False
                    self.open_full=False
                    if messagebox.askyesno('Não consegui restaurar o plano',
                        data[0]+'\n\nFechar assim mesmo? O painel tentará recuperar na próxima abertura.',
                        parent=self.root):
                        self.closing=True
                        self.worker.actions.put(('force-close',None))
        except Empty:
            pass
        self.root.after(150,self.poll)

    def close(self):
        if not self.closing:
            self.closing=True
            self.status.set('Encerrando e restaurando o plano…')
            self.worker.actions.put(('close',None))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--smoke',action='store_true',help='abertura de teste sem alterar planos')
    args=parser.parse_args()
    root=tk.Tk()
    root.withdraw()
    try:
        folder=state_folder()
        if args.smoke:
            # Diário novo: o teste não toca na instalação real.
            import tempfile
            with tempfile.TemporaryDirectory() as temp:
                panel=Panel(root,Path(temp))
                root.deiconify()
                root.after(900,panel.close)
                root.mainloop()
            return
        with lock_single(folder):
            Panel(root,folder)
            root.deiconify()
            root.mainloop()
    except (PowerError,OSError) as error:
        messagebox.showerror('Nitro no canto',str(error),parent=root)
        root.destroy()


if __name__=='__main__':
    main()
