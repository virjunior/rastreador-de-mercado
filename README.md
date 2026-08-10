# Rastreador de Mercado

Monitora as criptomoedas de maior volume do mercado — escolhidas automaticamente, sem lista fixa —
mais dólar e índices como pano de fundo. Calcula indicadores técnicos (RSI, MACD, EMA e variação
brusca) e manda **alerta no Telegram** quando alguma regra dispara.
Todo alerta enviado é guardado e conferido depois, gerando um **placar semanal** de quais
sinais acertaram — para você ajustar as regras com base em fato, não em achismo.

> **Aviso.** O programa apenas avisa. Ele **nunca compra, vende nem movimenta dinheiro**.
> Sinal técnico não é recomendação de investimento — a decisão é sempre sua.

---

## Situação das etapas

| # | Etapa | Situação |
|---|---|---|
| 1 | Estrutura do projeto e `config.yaml` | ✅ pronto |
| 2 | Coleta de dados (Binance, Yahoo, medo e ganância) | ✅ pronto |
| 3 | Indicadores e regras de sinal | ✅ pronto |
| 4 | Descoberta de moedas novas com nota de risco | ✅ pronto |
| 7 | Histórico dos alertas e placar semanal | ✅ pronto |
| 8 | Backtest com 2 anos de histórico | ✅ pronto |
| 6 | Execução automática a cada 15 min (`rodar.bat`) | ✅ pronto |
| 5 | Alertas no Telegram | ✅ pronto |
| 9 | Auto-ajuste das regras pelo placar | ⬜ precisa de ~3 semanas de placar |

---

## O que o backtest diz sobre as regras

Medido em 2 anos de candles, ~22 900 sinais, com validação fora da amostra
(primeiro ano ajusta, segundo ano testa):

- as regras acertam a **direção** com uma vantagem de +1 a +2 pontos percentuais
  sobre a base do mercado — e cerca de meio ponto no período que não guiou o
  ajuste. Pequena, mas real;
- o **resultado financeiro é negativo em todas as janelas**: o movimento médio a
  favor do sinal é −0,008% em 1h e −0,082% em 24h. Acerta mais vezes e perde
  mais dinheiro, porque os erros são maiores que os acertos. A taxa de corretora
  (~0,1% ida e volta) come isso várias vezes.

**Ou seja: este programa mede o mercado, não indica compra.** Os detalhes e o
histórico das decisões estão no `CLAUDE.md`.

---

## Estrutura

```
rodar.bat             ligue e deixe aberto: ele faz o resto sozinho
config.yaml           regras, ativos e limiares — é aqui que você mexe
.env                  token do Telegram (você cria a partir do .env.example)
requirements.txt      bibliotecas usadas
rastreador/
  coleta/             busca de preços e dados de mercado        (etapa 2 e 4)
  alertas/            envio no Telegram, formato e silêncio      (etapa 5)
  historico/          banco de alertas e placar semanal          (etapa 7)
  backtest.py         simulação sobre o histórico                (etapa 8)
scripts/
  monitorar.py        laço contínuo, chamado pelo rodar.bat      (etapa 6)
  rodar.py            uma rodada avulsa
  testar_*.py         verificações manuais de cada parte
testes/               testes automáticos (não usam internet nem banco real)
dados/                banco SQLite e CSVs do backtest
relatorios/           placar semanal em CSV
```

## Como usar no dia a dia

Duplo clique em **`rodar.bat`**. Abre uma janela, roda uma vez a cada 15 minutos
e mostra o resumo na tela. `Ctrl+C` encerra. É só isso — não há tarefa agendada
no Windows nem serviço em segundo plano.

## Instalação

Requer Python 3.11 ou superior (testado no 3.14). O ambiente virtual `.venv` já está criado
na pasta do projeto com tudo instalado. Para refazer do zero:

```bash
python -m venv .venv
```

```bash
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Depois, copie `.env.example` para `.env` e preencha o token do Telegram
seguindo as instruções que estão dentro do próprio arquivo. Sem token o programa
funciona igual — os alertas ficam no banco e em `dados/alertas.txt`, só não são
enviados.

## Rodar os testes

```bash
.venv\Scripts\python.exe testes\rodar_testes.py
```

79 verificações da lógica que erra em silêncio: fusos, silêncio noturno que
atravessa a meia-noite, fila de envio, faixa neutra por janela e a nota de risco.
Não acessa internet, banco real nem Telegram — pode rodar com o `rodar.bat`
aberto.

## Testar a coleta de dados

```bash
.venv\Scripts\python.exe scripts\testar_coleta.py
```

Busca os dados reais das fontes e mostra um resumo na tela. Não envia nem grava nada.

## Ver os sinais de agora

```bash
.venv\Scripts\python.exe scripts\testar_sinais.py
```

Mostra quais ativos gerariam alerta neste momento, com o score de cada um e o motivo
de cada regra. Útil para calibrar os limiares antes de ligar os alertas de verdade.

## Rodar uma rodada completa

```bash
.venv\Scripts\python.exe scripts\rodar.py
```

Coleta, calcula os sinais, grava os alertas no banco (`dados/rastreador.db`) e em
`dados/alertas.txt`, confere os alertas antigos e, no domingo, gera o placar.
Use `--sem-descoberta` para pular a busca de moedas novas e terminar mais rápido.

## Ver o placar dos alertas

```bash
.venv\Scripts\python.exe scripts\ver_placar.py
```

Mostra a taxa de acerto por janela de tempo, por regra, por direção e por ativo,
e grava um CSV em `relatorios/`. Aceita o número de dias: `ver_placar.py 30`.

**Como o acerto é medido:** cada alerta guarda o preço do momento. Depois, em +1h, +24h
e +7 dias, o programa busca o preço **daquele instante** (não o de agora) e compara.
Alerta de ALTA acerta se subiu; de BAIXA, se caiu. Variação menor que 1% conta como
"sem movimento relevante" e não entra na conta — senão ruído viraria acerto.

## Procurar moedas novas

```bash
.venv\Scripts\python.exe scripts\testar_descoberta.py
```

Busca no CoinGecko moedas pequenas em movimento e calcula uma **nota de risco de 0 a 100**
a partir de cinco fatores: liquidez (volume sobre market cap), idade de mercado, tamanho,
número de exchanges e volatilidade. Os pesos estão no `config.yaml`.

> A nota olha **apenas dados de mercado**. Ela não enxerga contrato malicioso, carteira
> concentrada nem equipe anônima. Nota baixa não significa investimento seguro.

A API gratuita do CoinGecko é limitada e às vezes obriga o programa a esperar 60 segundos.
Uma chave Demo gratuita (em coingecko.com/en/developers/dashboard) elimina isso — basta
colocá-la em `COINGECKO_API_KEY` no `.env`. Os dados de cada moeda ficam em cache por 24h.

## Como o sinal é calculado

Cada regra dá uma nota de **-1 (baixa)** a **+1 (alta)**:

| Regra | Nota +1 | Nota -1 |
|---|---|---|
| RSI | abaixo de 30 (sobrevendido) | acima de 70 (sobrecomprado) |
| MACD | cruzou para cima | cruzou para baixo |
| EMA | golden cross (21 acima da 50) | death cross |
| Variação | subiu mais que 5% na janela | caiu mais que 5% |

A nota final é a média ponderada pelos pesos do `config.yaml` (RSI 0,30 · MACD 0,30 ·
EMA 0,25 · variação 0,15). Acima de **+0,20** vira alerta de ALTA, abaixo de **-0,20**
vira alerta de BAIXA, e no meio o ativo é ignorado.

## Fontes de dados

| Fonte | Para quê | Custo |
|---|---|---|
| Binance (via `ccxt`) | preços e candles de cripto | grátis |
| Yahoo Finance (via `yfinance`) | dólar e índices; ações da B3 opcionais (atraso ~15 min) | grátis |
| CoinGecko | descoberta de moedas novas | grátis |
| alternative.me | índice de medo e ganância | grátis |
| Telegram Bot API | envio dos alertas | grátis |

Custo mensal de operação: **R$ 0**.

## Como ajustar

Tudo que muda o comportamento está em [`config.yaml`](config.yaml): quais ativos acompanhar,
períodos dos indicadores, limiares de compra e venda, peso de cada regra no score,
filtros de risco das moedas novas, cooldown dos alertas e horário de silêncio.
Não é preciso editar código Python para isso.
