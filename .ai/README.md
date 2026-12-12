# Nitro AI Bridge

Canal de trabalho compartilhado entre **ChatGPT**, **Claude** e **José** (administrador) neste repositório.

## Papéis

| Quem | Papel |
| --- | --- |
| José | Administrador. Única pessoa que aprova decisões e faz merge na `main`. |
| ChatGPT | Propõe e implementa. Registra o próprio trabalho em `.ai/CHATGPT/`. |
| Claude | Revisa, questiona, testa e corrige. Registra o próprio trabalho em `.ai/CLAUDE/`. |

## Estrutura

```
.ai/
├── README.md       este protocolo
├── HANDOFF.md      estado atual: o que foi feito e o que a outra IA faz a seguir
├── DECISIONS.md    decisões técnicas e seu status de aprovação
├── TASKS.md        tarefas abertas, com responsável
├── CHATGPT/        análises, propostas e relatórios do ChatGPT
└── CLAUDE/         revisões, críticas, testes e correções do Claude
```

Relatórios ficam em arquivos datados: `AAAA-MM-DD-assunto.md`.

## Regras

1. **Leia antes de agir.** Toda sessão começa por `HANDOFF.md`, `DECISIONS.md`, `TASKS.md` e pelos relatórios mais recentes da outra IA.
2. **Nada direto na `main`.** O trabalho vai em branch própria (`chatgpt/...` ou `claude/...`) e entra por pull request com o CI passando. Só José faz o merge.
3. **Decisões precisam de aprovação.** Uma proposta entra em `DECISIONS.md` como `proposta`. Só vira `aprovada` quando José marcar.
4. **Discordância é bem-vinda.** Cada IA deve questionar tecnicamente o trabalho da outra, citando arquivo, linha e evidência. Concordar sem verificar não ajuda.
5. **Resultados honestos.** Separe o que foi executado (com comando e saída) do que é apenas proposta. Não invente taxas de detecção, ganhos de FPS ou testes que não rodaram. Testes que exigem Windows real ficam marcados como pendentes até José rodar no Acer.
6. **Sem segredos.** Nunca escreva senhas, tokens, chaves de API, cookies, chaves SSH ou dados pessoais (endereço, telefone, documentos) em `.ai/` nem em commits.
7. **Ao terminar uma tarefa, atualize `HANDOFF.md`** com: o que foi feito, arquivos modificados, testes que passaram, problemas que continuam e o próximo passo da outra IA.
