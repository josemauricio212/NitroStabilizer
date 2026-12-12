# Decisões

Status possíveis: `proposta` · `aprovada` · `rejeitada` · `adiada`. Só José muda o status para `aprovada` ou `rejeitada`.

| ID | Data | Autor | Decisão | Status | Observação |
| --- | --- | --- | --- | --- | --- |
| D-001 | 2026-12-12 | Claude | Unificar NitroStabilizer e NitroRAMControl num único código com dois perfis (achado A1). | proposta | Afeta os dois repositórios. Hoje o código é idêntico, só `main.py` muda. |
| D-002 | 2026-12-12 | Claude | Fixar `psutil` com versão exata e hashes; instalar com `--require-hashes` (achado A3). | proposta | |
| D-003 | 2026-12-12 | Claude | Tirar `test-results.json` e `test-output.txt` do repositório e publicar como artifact do CI (achado A7). | proposta | |
