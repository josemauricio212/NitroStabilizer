from dataclasses import dataclass
from math import isfinite
@dataclass(frozen=True)
class Sample:
    ram: float | None=None
    commit: float | None=None
    cpu: float | None=None
    gpu: float | None=None
    vram: float | None=None
    temp: float | None=None
    disk: float | None=None
    ac: bool | None=None

def valid(x, hi=float('inf')):
    return isinstance(x,(int,float)) and not isinstance(x,bool) and isfinite(x) and 0<=x<=hi

def diagnose(s):
    out={}
    if valid(s.ram) and s.ram<1024: out['RAM']=3 if s.ram<512 else 2
    if valid(s.commit,100) and s.commit>=85: out['Commit']=3 if s.commit>=95 else 2
    if valid(s.vram,100) and s.vram>=90: out['VRAM']=2
    if valid(s.temp,120) and s.temp>=85: out['GPU quente']=2
    if valid(s.cpu,100) and valid(s.gpu,100):
        if s.cpu>=95 and s.gpu<75: out['CPU possível']=1
    if valid(s.gpu,100) and s.gpu>=95: out['GPU ocupada']=1
    if valid(s.disk) and s.disk<20: out['SSD']=2
    if s.ac is False: out['Bateria']=2
    return out
ADVICE={'RAM':'Feche apps selecionados; reduza texturas se necessário.','Commit':'Mantenha paginação automática; revise apps.','VRAM':'Teste texturas menores e RT desligado.','GPU quente':'Confira ventilação e NitroSense; limite FPS.','CPU possível':'Confirme com frametime/GPU Busy; não é diagnóstico definitivo.','GPU ocupada':'Se FPS insuficiente, reduza resolução interna ou RT.','SSD':'Libere espaço manualmente no volume do Windows.','Bateria':'Conecte o carregador original.'}
ALLOW=frozenset('chrome.exe msedge.exe firefox.exe brave.exe opera.exe vivaldi.exe discord.exe spotify.exe telegram.exe whatsapp.exe ms-teams.exe slack.exe zoom.exe'.split())
def may_close(name,selected,same_user,same_session,same_identity,is_game,is_self):
    return (isinstance(name,str) and name.casefold() in ALLOW and name.casefold() in selected and same_user is True and same_session is True and same_identity is True and is_game is False and is_self is False)

import csv
def parse_nvidia(text):
    """Primeira GPU da saída CSV do nvidia-smi -> (uso %, VRAM %, temperatura °C). Campos [N/A] viram None."""
    def num(s):
        try: v=float(s.strip())
        except (ValueError,AttributeError): return None
        return v if isfinite(v) else None
    for line in csv.reader((text or '').splitlines()):
        if len(line)!=5: continue
        gpu,used,total,temp=map(num,line[1:])
        return gpu,(used/total*100 if used is not None and total and total>0 else None),temp
    return None,None,None

def table_order(current,rows,frozen,limit=60):
    """Ordem das linhas (PIDs em texto). Com um processo selecionado (frozen), nada muda de lugar: some quem fechou e os novos entram no fim."""
    wanted=[str(r[0]) for r in rows[:limit]]
    if not frozen: return wanted
    alive={str(r[0]) for r in rows}
    keep=[i for i in current if i in alive]; seen=set(keep)
    return keep+[i for i in wanted if i not in seen]
