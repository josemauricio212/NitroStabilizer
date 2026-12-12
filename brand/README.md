# Nitro — sistema visual minimalista

Aplicação em NitroRAMControl e NitroStabilizer. Projeto independente, sem vínculo com Acer; não use marcas oficiais como ícone de distribuição.

## Paleta
- Fundo #0B0B0D; painel #1A1A1E; texto #FFFFFF; texto secundário #9AA0A6; bordas #35353D; acento #FF0033; botão #B90029 com texto branco.

## Tipografia e grade
Segoe UI nativa, títulos 23 pt, métricas 15 pt, rótulos 9–10 pt. Grade de quatro colunas, espaçamento de 8–16 px, bordas discretas. Sem animação permanente ou dependências gráficas extras.

## Ícones
Sistema de 16 ícones lineares, viewBox 24x24, espessura 1.65, branco com detalhe vermelho. O ícone próprio usa duas diagonais e linha transversal. Use texto junto aos ícones de ação; preserve contraste e estados de foco/desabilitado.

## Dashboard
O aplicativo mostra RAM disponível, commit, CPU pico lógico, GPU/VRAM/temperatura quando disponíveis, espaço em disco e alimentação. N/D significa indisponível. Não confundir espaço livre com atividade do SSD. FPS e RPM são conceitos ainda não integrados. Não afirme ganho de desempenho sem medição.

## Arquivos
- `dashboard.html`: referência estática local, sem dados inventados.
- `icons.svg`: prancha vetorial.
- `mark.svg`: símbolo independente.
- `manual-de-marca.pdf`: guia compacto em PDF.
- `../nitro_theme.py`: tema real Tkinter.

Referência estética: Acer Nitro (https://www.acer.com/br-pt/laptops/nitro/index) e imagens apresentadas pelo usuário. A estética preto/vermelho não implica endosso.
