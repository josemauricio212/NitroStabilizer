# NitroStabilizer 2.0

Utilitário local para Windows 11, Acer Nitro V15 ANV15-52-57MC: i5-13420H, RTX 4050 6 GB, 8 GB DDR5, SSD 512 GB. Sem elevação de privilégios, sem alteração de registro, serviços, pagefile, drivers, clocks ou plano de energia. Python 3.10+ (recomendado 3.12), tkinter e psutil. Não é um aumento garantido de FPS.

## Instalação
1. Instale Python oficial https://www.python.org/downloads/windows/ com launcher py e Tcl/Tk.
2. Baixe o código (Code > Download ZIP) e extraia. Execute INICIAR.cmd. Na primeira execução, instala psutil em ambiente virtual local (internet necessária).
3. Abra o jogo; selecione seu processo e clique Proteger processo do jogo selecionado. Marque somente apps que podem ser fechados, salve arquivos, confirme Modo Gamer.
4. A consulta NVIDIA é opcional: pode ativar a GPU dedicada e aumentar consumo. Se indisponível, mostra N/D. Fechamento é por WM_CLOSE em janelas visíveis da mesma conta e sessão, somente allowlist, sem matar processos; apps na bandeja podem permanecer. Reabra manualmente.
5. Relatórios CSV em %LOCALAPPDATA%\NitroStabilizer. Não são enviados a servidores. Diferença da RAM disponível antes/depois não representa ganho causal.

## Testes
Python test_core.py: 2 milhões de estados sintéticos do motor de regras, 3 testes unitários, inclusive política de fechamento. Resultado registrado em test-results.json. Sintaxe Python verificada na versão distribuída; GUI, coleta Windows, fechamento real, jogos e FPS ainda não testados no Acer. Valores de alerta são heurísticas, não limites oficiais. RAM residente por processo pode incluir memória compartilhada. GPU ocupada não prova gargalo; CPU pico é apenas indício; não mede FPS, frametime, latência de disco ou temperatura CPU. Não há garantia de ausência de bugs. Não use os dois utilitários ao mesmo tempo para evitar redundância.

## Referências técnicas
- Acer: https://br-store.acer.com/notebook-acer-anv15-52-57mc--ci513420h--8gb--512gb-ssd--rtx4050--agpos--black--fhd-15-6-nh-u1tal-004/p
- Microsoft: https://learn.microsoft.com/en-us/windows/win32/memory/memory-performance-information
- Microsoft: https://learn.microsoft.com/en-us/troubleshoot/windows-client/performance/how-to-determine-the-appropriate-page-file-size-for-64-bit-versions-of-windows
- NVIDIA: https://nvidia.custhelp.com/app/answers/detail/a_id/3751/kw/platform
- Intel PresentMon (medição externa de FPS/frametime): https://game.intel.com/us/intel-presentmon/

Perfil Stabilizer: encerramento automático da sessão quando o processo protegido termina e atalho de configurações gráficas. O novo aplicativo não aplica prioridade ou plano de energia; escolha o perfil no NitroSense manualmente.

## Identidade visual
Tema minimalista aplicado à interface Tkinter, com cartões de telemetria real. Veja o [manual de marca em PDF](brand/manual-de-marca.pdf), a [prancha de 16 ícones](brand/icons.svg), o [dashboard conceitual](brand/dashboard.html) e as [diretrizes de identidade](brand/README.md). Projeto independente, sem vínculo com Acer.
