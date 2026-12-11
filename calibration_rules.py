"""Pure, non-mutating hypotheses for a stuttering capture."""
from math import isfinite


def _valid(value, maximum):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and isfinite(value) and 0 <= value <= maximum)


def classify(cpu_pct=None, gpu_pct=None, ram_pct=None, vram_pct=None,
             temp_c=None, hitch_pct=None, disk_ms=None):
    if not _valid(hitch_pct, 100) or hitch_pct < 5:
        return ()
    out = []
    for key, value, minimum, maximum in (
        ('thermal', temp_c, 90, 120), ('ram', ram_pct, 90, 100),
        ('vram', vram_pct, 95, 100), ('gpu', gpu_pct, 95, 100),
    ):
        if _valid(value, maximum) and value >= minimum:
            out.append(key)
    if (_valid(cpu_pct, 100) and cpu_pct >= 90
            and _valid(gpu_pct, 100) and gpu_pct < 85):
        out.append('cpu')
    if _valid(disk_ms, 1e6) and disk_ms >= 25:
        out.append('disk')
    return tuple(out)


ADVICE = {
    'thermal': ('GPU quente', 'Confirme queda de clock sob carga. Teste um limite de FPS e confira a ventilação.'),
    'ram': ('RAM física em uso elevado', 'Teste sem apps pesados em segundo plano, fechados por você. Se repetir com os 8 GB, compare com 16 GB.'),
    'vram': ('VRAM próxima do limite', 'Baixe texturas um nível e repita o trecho.'),
    'gpu': ('GPU muito ocupada', 'Se o FPS estiver abaixo da meta, teste DLSS Quality, se disponível, ou reduza a escala de resolução.'),
    'cpu': ('Possível limite de CPU', 'Confirme com GPU Busy e o mesmo trecho sem limite de FPS. Se confirmado, reduza opções de simulação ou densidade, se houver.'),
    'disk': ('Latência elevada no disco', 'Confirme se é o SSD do jogo e se coincide com as travadas; pause downloads ou cópias e repita.'),
}
