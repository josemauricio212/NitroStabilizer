# Revisão inicial: NitroStabilizer 2.0

- **Autor:** Claude
- **Data:** 2026-12-12
- **Commit revisado:** `cbe19b1` (`main`)
- **Escopo:** `app.py`, `core.py`, `main.py`, `nitro_theme.py`, `test_core.py`, `INICIAR.cmd`, `requirements.txt`, `.github/workflows/test.yml`

Até esta data `.ai/` não existia, então não havia decisões nem relatórios do ChatGPT para ler. Esta revisão parte só do código.

## Testes executados

| Teste | Ambiente | Resultado |
| --- | --- | --- |
| `python test_core.py` (3 testes unitários) | Linux, Python 3.13, psutil 7.2.2 | 3/3 ok |
| Varredura de 2.000.000 estados sintéticos | mesmo | 0 falhas, cerca de 5 s |
| `app.py` (interface, coleta Windows, `WM_CLOSE`, nvidia-smi) | — | **Não testado.** Exige Windows 11 real. |

## Achados

Gravidade: **Alta** = corrigir antes da próxima versão · **Média** = corrigir em breve · **Baixa** = melhoria · **Info** = sem ação.

### A1 · Alta · Arquitetura: código duplicado entre dois repositórios

`app.py`, `core.py`, `nitro_theme.py`, `test_core.py`, `INICIAR.cmd` e `.gitignore` são **byte a byte idênticos** em NitroStabilizer e NitroRAMControl. Só `main.py` muda (uma linha: `main("Stabilizer")` contra `main("RAMControl")`). A diferença de perfil já é tratada dentro de `app.py` via `mode`.

- **Risco:** cada correção precisa ser feita duas vezes. As cópias vão divergir e um bug corrigido num repositório continua no outro.
- **Proposta:** um único repositório (por exemplo `NitroMonitor`) com dois atalhos de inicialização (`--profile stabilizer` e `--profile ramcontrol`), ou um pacote compartilhado do qual os dois dependam. **Decisão do José** (ver D-001).

### A2 · Média · Compatibilidade: só reconhece a RTX 4050

`app.py:51`: `if len(line)!=5 or '4050' not in line[0]: continue`

Com qualquer outra GPU NVIDIA (RTX 3050, 4060 etc.) a telemetria de GPU, VRAM e temperatura fica sempre em `N/D`, sem explicação. O texto da interface (`app.py:84`, `app.py:96`) também fixa "RTX 4050".

- **Proposta:** aceitar a primeira GPU NVIDIA retornada (ou a de maior VRAM), mostrar o nome real e só cair em `N/D` quando o nvidia-smi não existir ou falhar.

### A3 · Média · Cadeia de fornecimento: dependência sem versão fixa e sem hash

`requirements.txt`: `psutil>=6,<9`. `INICIAR.cmd` roda `pip install -r requirements.txt` na primeira execução, ou seja, cada usuário pode receber uma versão diferente, sem verificação de integridade.

- **Proposta:** fixar a versão exata com hashes (`pip-compile --generate-hashes`) e instalar com `pip install --require-hashes -r requirements.txt`, no `INICIAR.cmd` e no CI.

### A4 · Média · Testes: a varredura confirma a si mesma

Em `test_core.py:19-30`, as asserções da varredura reescrevem a mesma regra de `core.diagnose` (por exemplo `0 if r is None or r>=1024 else 3 if r<512 else 2`). Se um limiar estiver errado no código e no teste, os 2 milhões de estados passam do mesmo jeito. O número impressiona no README, mas mede pouco.

E a parte mais arriscada do programa, `app.py`, não tem nenhum teste: parsing do nvidia-smi, `collect()`, a decisão de fechamento em `activate()` e `close_windows()`.

- **Proposta:**
  1. Trocar a varredura por uma tabela curta de casos-limite explícitos (valores esperados escritos à mão, a partir da especificação).
  2. Extrair o parsing da saída do nvidia-smi para uma função pura em `core.py` e testar com saídas reais e malformadas.
  3. Testar `activate()` com `psutil` simulado (mock): PID reutilizado, processo de outro usuário, outra sessão, o próprio jogo protegido.
  4. Ajustar o README para não apresentar a varredura como cobertura.

### A5 · Baixa · Desempenho: E/S no thread da interface

`app.py:177-187`: a cada 3 s o thread do Tk apaga e recria até 60 linhas da tabela e abre, escreve e fecha o CSV. Num SSD isso é leve, mas se o disco engasgar a janela trava.

- **Proposta:** manter o arquivo CSV aberto durante a sessão (ou gravar no worker) e atualizar só as linhas que mudaram.

### A6 · Baixa · Instalação: venv quebrado não se recupera

`INICIAR.cmd` cria `.venv` uma vez com o Python do momento. Se esse Python for desinstalado ou trocado, o `.venv` fica inválido e o script mostra só "Falha", sem recriar o ambiente. Também não confere a versão mínima (o código exige 3.10+ por causa de `float | None` em `core.py`).

- **Proposta:** antes de usar o `.venv`, checar `sys.version_info >= (3, 10)`. Se a checagem falhar, recriar o ambiente e mostrar a versão encontrada na mensagem.

### A7 · Baixa · Artefatos de teste versionados

`test-results.json` e `test-output.txt` estão no repositório, e `test_core.py` reescreve `test-results.json` toda vez que roda. Resultado: o repositório fica com alterações pendentes depois de rodar os testes, e o arquivo versionado pode não corresponder ao código atual.

- **Proposta:** publicar os resultados como *artifact* do GitHub Actions e tirar os dois arquivos do controle de versão.

### A8 · Info · Risco residual aceitável em `close_windows`

`app.py:35-38` revalida `create_time` antes de cada `PostMessageW`, o que trata reutilização de PID. Ainda sobra uma janela de microssegundos entre a checagem e o envio, mas o efeito é só um `WM_CLOSE` (o app pode recusar ou pedir para salvar), nunca um encerramento forçado. **Não mudar.** Fica registrado como risco conhecido.

### A9 · Info · Pontos fortes (manter)

- Sem admin, sem matar processos, sem mexer em registro, serviços, pagefile ou plano de energia.
- O fechamento exige cinco condições juntas: allowlist, seleção explícita, mesmo usuário, mesma sessão e identidade por `create_time`. Também exclui o jogo protegido e o próprio app.
- A consulta à GPU é opcional e o README avisa que ela pode acordar a placa dedicada.
- O CSV não registra nomes de processos.
- O README é honesto sobre limites ("não é ganho causal", "dados ausentes não significam normalidade").

## O que eu não verifiquei

- Comportamento real no Windows 11 Home e Pro (interface, `GetPerformanceInfo`, `ProcessIdToSessionId`, `EnumWindows`).
- Se o nvidia-smi fica em `System32` em todas as versões de driver.
- Consumo real de CPU e RAM do próprio app no Acer.
