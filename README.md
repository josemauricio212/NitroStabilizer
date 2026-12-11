# NitroStabilizer 3.0

Utilitário local para Windows 11, Acer Nitro V15 ANV15-52-57MC: i5-13420H, RTX 4050 6 GB, 8 GB DDR5, SSD 512 GB. Sem elevação de privilégios, sem alteração de registro, serviços, pagefile, drivers, clocks na interface de monitoramento. Python 3.10+ (recomendado 3.12), tkinter e psutil. Não é um aumento garantido de FPS.

## Nitro no canto

Abra **ABRIR_CANTO.cmd**, ou clique em **Painel de canto** na janela principal.
O painel fica no canto superior direito com CPU e RAM ao vivo. Arraste pelo
rótulo NITRO se quiser mudá-lo de lugar. Para ver por cima do jogo, use o modo
janela sem bordas; tela cheia exclusiva pode ocultá-lo.

- **Monitor:** padrão de cada abertura. Não aplica plano novo.
- **Jogo:** seleciona **Equilibrado**. **Silencioso** seleciona **Economia de
  energia**, se disponibilizado pelo Windows. São planos já existentes;
  não são perfis de ventoinha do NitroSense.
- **Automático:** em **Opções**, selecione o .exe real do jogo e ative o modo.
  Na tomada, aplica Equilibrado depois de ~4 segundos com o jogo em foco.
  Depois de ~6 segundos fora do jogo, ou logo após desconectar o carregador,
  restaura o plano anterior. Se Equilibrado já estava ativo, não há troca.
- Volte a **Monitor** ou feche o painel para restaurar. Se o programa for
  interrompido à força, reabra para recuperar o plano se ele ainda for o
  aplicado pelo painel. Se você mudou o plano fora do Nitro, ele não o
  sobrescreve. Também é possível voltar pelo Painel de Controle do Windows.

O painel de canto nunca fecha apps, não se injeta no jogo, não mexe em BIOS,
ventoinhas, prioridade, RAM ou drivers e não baixa nada por conta própria
durante a execução. A primeira instalação usa o mesmo ambiente Python do app.
A opção automática vale só para a sessão. A única mudança de sistema pode ser
o plano de energia documentado pelo [Microsoft Powercfg](https://learn.microsoft.com/pt-br/windows-hardware/design/device-experiences/powercfg-command-line-options).
Planos ausentes ou uma troca recusada pelo Windows não são contornados.
Não há ganho de FPS garantido. **Abrir histórico de ajustes** mostra o registro local do painel. Para relatório de desempenho, use a interface completa.

## Monitoramento e relatório de sessão

1. Se quiser acompanhar um jogo específico, selecione-o na lista e clique
   **Proteger processo do jogo selecionado**. Sem isso, monitore o sistema em geral.
2. Clique **Iniciar monitoramento (só leitura)**. Essa opção não fecha apps,
   mesmo se houver caixas de fechamento marcadas. Habilite a consulta RTX
   se quiser registrar a temperatura, uso e VRAM da GPU e o sensor estiver disponível.
3. Clique **Encerrar sessão**. O painel salva CSV e HTML localmente; use
   **Abrir último relatório** ou **Abrir relatórios** para ver o histórico.
   Se o processo protegido sair, a sessão termina automaticamente.
4. Se gravou FPS com o PresentMon, use **Gerar relatório de CSV…**, selecione
   o CSV da sessão e anexe o CSV da mesma jogatina. O programa não instala,
   inicia ou captura via PresentMon sozinho. Não confunda uso da GPU com FPS.

O HTML registra mínimos, médias, picos, gráficos e alertas com sugestões
de próximos testes. Dados ausentes aparecem como **Não medido**. Os discos
são medidos em conjunto, não por jogo; não há sensor de CPU/ventoinha universal
nesta versão. Não há servidor ou envio de telemetria.

Também é possível gerar o HTML no terminal:

```powershell
py -3 -m session_report session.csv --presentmon captura.csv --process re4.exe --fps 60
```

## Calibrador por jogo

Use **Calibrar jogo** para comparar duas capturas do PresentMon e salvar um perfil de referência. Veja o [guia e o laboratório de 2 bilhões de combinações sintéticas](CALIBRADOR.md).

## Instalação
1. Instale Python oficial https://www.python.org/downloads/windows/ com launcher py e Tcl/Tk.
2. Baixe o código (Code > Download ZIP) e extraia. Execute INICIAR.cmd. Na primeira execução, instala psutil em ambiente virtual local (internet necessária).
3. Abra o jogo; selecione seu processo e clique Proteger processo do jogo selecionado. Marque somente apps que podem ser fechados, salve arquivos, confirme Modo Gamer.
4. A consulta NVIDIA é opcional: pode ativar a GPU dedicada e aumentar consumo. Se indisponível, mostra N/D. Fechamento é por WM_CLOSE em janelas visíveis da mesma conta e sessão, somente allowlist, sem matar processos; apps na bandeja podem permanecer. Reabra manualmente.
5. Relatórios CSV em %LOCALAPPDATA%\NitroStabilizer. Não são enviados a servidores. Diferença da RAM disponível antes/depois não representa ganho causal.

## Testes
Python test_core.py: 2 milhões de estados sintéticos do motor de regras, 3 testes unitários, inclusive política de fechamento. Resultado registrado em test-results.json. Sintaxe Python verificada na versão distribuída; GUI, coleta Windows, fechamento real, jogos e FPS ainda não testados no Acer. Valores de alerta são heurísticas, não limites oficiais. RAM residente por processo pode incluir memória compartilhada. GPU ocupada não prova gargalo; pico de CPU é apenas indício. O monitor não mede FPS ou frametime diretamente: o calibrador importa esses dados do PresentMon. O programa não mede latência de disco nem temperatura da CPU. Não há garantia de ausência de bugs. Não use os dois utilitários ao mesmo tempo para evitar redundância.

## Referências técnicas
- Acer: https://br-store.acer.com/notebook-acer-anv15-52-57mc--ci513420h--8gb--512gb-ssd--rtx4050--agpos--black--fhd-15-6-nh-u1tal-004/p
- Microsoft: https://learn.microsoft.com/en-us/windows/win32/memory/memory-performance-information
- Microsoft: https://learn.microsoft.com/en-us/troubleshoot/windows-client/performance/how-to-determine-the-appropriate-page-file-size-for-64-bit-versions-of-windows
- NVIDIA: https://nvidia.custhelp.com/app/answers/detail/a_id/3751/kw/platform
- Intel PresentMon (medição externa de FPS/frametime): https://game.intel.com/us/intel-presentmon/

Perfil Stabilizer: encerramento automático da sessão quando o processo protegido termina e atalho de configurações gráficas. A interface principal não aplica prioridade ou plano de energia. A opção Nitro no canto pode alternar somente entre os planos descritos acima.
