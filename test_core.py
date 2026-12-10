import itertools,json,time,unittest
from core import *
class Tests(unittest.TestCase):
    def test_ram(self):
        for value,expected in [(0,3),(511,3),(512,2),(1023,2),(1024,0),(8192,0),(None,0),(-1,0),(float('nan'),0)]:
            self.assertEqual(diagnose(Sample(ram=value)).get('RAM',0),expected)
    def test_policy(self):
        for name in list(ALLOW)+['steam.exe','obs64.exe','MsMpEng.exe','svchost.exe','game.exe','nvidia.exe',None]:
            for flags in itertools.product([False,True],repeat=6):
                self.assertEqual(may_close(name,{name} if flags[0] else set(),*flags[1:]),name in ALLOW and flags==(True,True,True,True,False,False))
    def test_missing(self): self.assertEqual(diagnose(Sample()),{})

def sweep():
    ram=[None,0,256,511,512,768,1023,1024,2048,8192]
    pct=[None,0,25,50,74,75,85,90,95,100]
    temp=[None,30,50,65,75,80,84,85,90,100]
    disk=[None,0,1,5,10,19,20,30,100,400]
    count=0; start=time.perf_counter()
    for r,c,p,g,v,t,a in itertools.product(ram,pct,pct,pct,pct,temp,[False,True]):
        # Full grid is 20 million; sample a deterministic 1/10 of it.
        # use disk and temperature diagonal rotation to retain all boundary values.
        d=disk[(ram.index(r)+pct.index(c)+pct.index(p)+pct.index(g)+pct.index(v)+temp.index(t))%10]
        out=diagnose(Sample(r,c,p,g,v,t,d,a))
        assert out.get('RAM',0)==(0 if r is None or r>=1024 else 3 if r<512 else 2)
        assert out.get('Commit',0)==(0 if c is None or c<85 else 3 if c>=95 else 2)
        assert ('VRAM' in out)==(v is not None and v>=90)
        assert ('GPU quente' in out)==(t is not None and t>=85)
        assert ('SSD' in out)==(d is not None and d<20)
        assert ('Bateria' in out)==(not a)
        assert ('CPU possível' in out)==(p is not None and g is not None and p>=95 and g<75)
        assert ('GPU ocupada' in out)==(g is not None and g>=95)
        count+=1
    assert count==2_000_000
    return {'synthetic_states':count,'failed_assertions':0,'seconds':round(time.perf_counter()-start,2),'scope':'Rule engine only; not Windows or real games.'}
if __name__=='__main__':
    if not unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests)).wasSuccessful(): raise SystemExit(1)
    result=sweep(); print(result)
    with open('test-results.json','w',encoding='utf-8') as f: json.dump(result,f,indent=2)
