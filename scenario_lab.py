"""Laboratório sintético: grade explícita, classes ponderadas e sondas individuais."""
import argparse
from collections import Counter
from itertools import product
import json
from math import prod

from calibration_rules import classify


# Ordem da assinatura posicional de classify(). As unidades são percentuais,
# graus Celsius ou milissegundos. São níveis de simulação, não logs de jogos.
AXES = (
    tuple(range(1, 101)),       # CPU
    tuple(range(1, 101)),       # GPU
    tuple(range(55, 101, 5)),   # RAM
    tuple(range(55, 101, 5)),   # VRAM
    tuple(range(55, 101, 5)),   # temperatura
    tuple(range(10)),          # ocorrências acima do tempo-alvo (%)
    tuple(range(15, 35)),      # latência de disco (ms)
)

# Limiares da especificação, independentes da implementação do classificador.
# GPU tem três faixas por também participar da hipótese de limite de CPU.
STARTS = ((90,), (85, 95), (90,), (95,), (90,), (5,), (25,))
BASE = (90, 84, 90, 95, 90, 5, 25)


def expected(cpu, gpu, ram, vram, temp, hitch, disk):
    """Oráculo com a ordem de apresentação das hipóteses."""
    if hitch is None or hitch < 5:
        return ()
    candidates = (
        ("thermal", temp is not None and temp >= 90),
        ("ram", ram is not None and ram >= 90),
        ("vram", vram is not None and vram >= 95),
        ("gpu", gpu is not None and gpu >= 95),
        ("cpu", cpu is not None and cpu >= 90 and gpu is not None and gpu < 85),
        ("disk", disk is not None and disk >= 25),
    )
    return tuple(flag for flag, condition in candidates if condition)


def partition(axis, starts):
    return tuple(
        tuple(v for v in axis if sum(v >= start for start in starts) == i)
        for i in range(len(starts) + 1)
    )


def verify(values):
    want = expected(*values)
    got = classify(*values)
    if got != want:
        raise AssertionError(f"Valores {values}: esperado {want}, recebido {got}")
    return got


def run():
    bins = [partition(axis, starts) for axis, starts in zip(AXES, STARTS)]
    for axis, groups in zip(AXES, bins):
        if not all(groups) or tuple(v for group in groups for v in group) != axis:
            raise AssertionError("A partição perdeu ou duplicou um nível da grade.")
        if len(set(axis)) != len(axis):
            raise AssertionError("Níveis do mesmo eixo devem ser únicos.")
    theoretical = prod(map(len, AXES))
    if theoretical != 2_000_000_000:
        raise AssertionError(f"Grade imprevista: {theoretical}")

    found = Counter()
    combinations_by_flag = Counter()
    tested = set()
    groups_tested = 0

    def check_once(values):
        if values not in tested:
            verify(values)
            tested.add(values)

    for groups in product(*bins):
        rep = tuple(values[0] for values in groups)
        check_once(rep)
        result = expected(*rep)
        weight = prod(map(len, groups))
        found[result] += weight
        combinations_by_flag.update({flag: weight for flag in result})
        groups_tested += 1

        # Testa o extremo alto de cada classe em conjunto e varia todos os
        # níveis de um eixo por vez, nos contextos extremos de todos os outros.
        upper_rep = tuple(values[-1] for values in groups)
        for anchor in (rep, upper_rep):
            check_once(anchor)
            for idx, group in enumerate(groups):
                for value in group:
                    check_once(anchor[:idx] + (value,) + anchor[idx + 1:])

    if sum(found.values()) != theoretical:
        raise AssertionError("Os pesos das classes não somam o espaço da grade.")

    # Os valores contínuos nos limiares e a telemetria ausente são validados
    # fora da contagem da grade. O oráculo também garante a direção esperada
    # ao cruzar cada limiar (inclusive queda da hipótese de CPU aos 85% de GPU).
    boundaries = {BASE, (None,) * len(BASE)}
    for idx, starts in enumerate(STARTS):
        for threshold in starts:
            for value in (threshold - .01, threshold, threshold + .01, None):
                boundaries.add(BASE[:idx] + (value,) + BASE[idx + 1:])
    for values in boundaries:
        verify(values)

    return {
        "sinteticos_modelados": theoretical,
        "classes_ponderadas": groups_tested,
        "cenarios_distintos_executados_na_grade": len(tested),
        "sondas_adicionais_fora_da_grade": len(boundaries - tested),
        "com_hipotese": theoretical - found[()],
        "sem_hipotese": found[()],
        "combinacoes_por_hipotese_com_sobreposicao": dict(combinations_by_flag),
        "escopo": (
            "Grade sintética representada por classes; não são 2 bilhões de execuções "
            "individuais nem medições de hardware. Contagens ponderadas descrevem "
            "esta grade, não a frequência de gargalos em jogos."
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", help="Salvar relatório JSON neste caminho.")
    args = parser.parse_args()
    payload = json.dumps(run(), ensure_ascii=False, indent=2)
    if args.output:
        from pathlib import Path
        Path(args.output).write_text(payload + "\n", encoding="utf-8")
    print(payload)


if __name__ == "__main__":
    main()
