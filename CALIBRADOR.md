# NitroStabilizer 3.0: calibrador por jogo

O calibrador é local e não modifica jogos, Registro, driver, paginação ou
ventoinhas. Ele compara duas medições, mostra hipóteses e salva perfis de
referência. A função antiga de fechamento opcional fica separada: o calibrador
nunca encerra aplicativos. Não use NitroStabilizer e NitroRAMControl juntos.

## Primeiro teste: Resident Evil 4

1. No Windows, abra o jogo (ou a demo) e o
   [PresentMon](https://github.com/GameTechDev/PresentMon/releases). Na primeira
   comparação, jogue na tomada, em 1080p, sem ray tracing. Faça um aquecimento
   para que a primeira execução não contamine o resultado.
2. Capture A e B por 30–60 segundos cada no mesmo trecho, de preferência
   repetindo A/B. Mude só um ajuste; por exemplo, A com FPS livre e B com limite
   de 60 FPS no jogo. Exporte os CSVs de quadros, não os de metadados. A captura
   precisa das colunas `Application` e `MsBetweenPresents`.
3. No NitroStabilizer, clique **Calibrar jogo**. Se houver vários aplicativos
   no CSV, informe o executável exato (veja a coluna `Application`). Se quiser
   investigar CPU, GPU, RAM e VRAM, anexe o CSV da sessão Nitro que corresponde
   a B, sem marcar aplicativos para fechar. A consulta NVIDIA é opcional e
   pode consumir energia. Informe a RAM instalada e, se tiver medido, a
   latência do SSD do jogo. Sem sensor, o app não inventa um diagnóstico.
4. **Comparar A/B** mostra FPS médio, P99 (tempo abaixo do qual ficaram
   aproximadamente 99% dos quadros), proporção de quadros acima do dobro
   do orçamento da meta e um gráfico. A linha pontilhada mostra o limiar;
   a escala horizontal é a progressão normalizada por número de quadros.
5. Se a comparação for repetível, descreva o ajuste B e salve a referência
   **Silencioso** ou **Desempenho**. O app não aplica esses perfis nem mede
   decibéis. Compare o ruído separadamente, na mesma posição.

Também funciona pelo terminal:

```powershell
py -3 -m calibration antes.csv depois.csv --process re4.exe --fps 60
py -3 -m calibration antes.csv depois.csv --process re4.exe --fps 60 --telemetry session_B.csv --ram-gib 8
py -3 scenario_lab.py --output relatorio_cenarios.json
```

## Hipóteses e o que testar

| Sinal em B | Próximo teste, sem alterar vários fatores de uma vez |
| --- | --- |
| Pressão de RAM | Compare sem apps pesados. Se continuar com 8 GB, compare com 16 GB. |
| VRAM alta | Reduza texturas um nível; compare o mesmo trecho. |
| GPU muito ocupada e FPS insuficiente | Teste DLSS Quality se houver, ou reduza a escala de resolução. |
| Pico de CPU com GPU folgada | Exclua limite de FPS e confirme com GPU Busy; teste menor densidade ou simulação. |
| GPU quente | Confira se o clock cai sob carga. Compare limite de FPS e ventilação. |
| Latência alta no SSD do jogo | Confirme coincidência com as travadas; pause cópias/downloads e repita. |

Os alertas são heurísticos. O resumo da sessão usa o P90 das amostras
disponíveis, sem sincronizar relógios nem provar que o processo do jogo
causou um pico global. Não é um detector de compilação de shaders, problemas
de rede ou defeitos físicos. CSVs capturam o intervalo entre chamadas de
apresentação, que não é necessariamente a cadência exibida no painel.

## Estrutura e validação

```text
app.py                   Interface existente + botão Calibrar jogo
calibration_ui.py        Janela A/B, gráfico e exportação de perfil
calibration.py           Importação PresentMon, telemetria, métricas e CLI
calibration_rules.py     Hipóteses e recomendações, sem efeitos no sistema
scenario_lab.py          Grade sintética e verificação ponderada
test_calibration.py      Testes de importação, métricas, regras e CLI
test_scenario_lab.py     Testes do laboratório sintético
.github/workflows/       Testes automatizados no Windows
```

O universo de **2.000.000.000** entradas vem de
`100 × 100 × 10 × 10 × 10 × 10 × 20` níveis de CPU, GPU, RAM, VRAM,
temperatura, quadros lentos e latência de disco. As regras só mudam ao
cruzar limiares definidos; por isso 192 classes ponderadas representam
esse universo. O laboratório executa casos representativos, variações nos
eixos e sondas perto dos limiares. Isso não equivale a executar dois
bilhões de testes separados nem a observar dois bilhões de gargalos reais.
