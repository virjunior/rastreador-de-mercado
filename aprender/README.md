# Aprender — o bot professor (etapa 11)

Esta pasta é **pessoal do Junior** e **não faz parte do programa**. Nada aqui é
importado por `rastreador/`, nada aqui é varrido pelos testes, e nada aqui pode
quebrar o `rodar.bat`. É o motivo de o repositório ser privado.

Última atualização: 10/08/2026 — canal e ritmo decididos; etapa 11a construída.

---

## Como ficou decidido (10/08/2026)

Três decisões que mudam o desenho acima:

| Decisão | Por quê |
|---|---|
| **Bot separado** (token próprio) | duas conversas na lista do Telegram: alertas de um lado, aula do outro. Some a briga do `getUpdates`, e o professor pode quebrar sem derrubar o alerta |
| **Digest diário + sob demanda** | aula empurrada em cima de cada alerta dobra as mensagens e embola. O quiz sai uma vez por dia; o resto o usuário puxa |
| **O código não mora aqui** | esta pasta continua só com os `.md` pessoais. O programa está em `professor/`, na raiz |

`professor/` importa de `rastreador/`; **o contrário nunca**. Os dois só
compartilham o arquivo SQLite — o professor lê os alertas e as checagens que o
rastreador já gravou.

Site descartado por ora: a página é barata (dá para gerar do próprio banco),
mas quiz por formulário precisa de servidor, e página local ninguém abre. Fica
como possível etapa 12 — ela só leria o mesmo banco, sem refazer nada, e
ganharia justamente onde o Telegram é ruim: tabela e gráfico.

### Etapas da 11

| # | Etapa | Situação |
|---|---|---|
| 11a | Receber botão: `getUpdates` com offset, tabela `palpites` | ✅ pronto |
| 11b | Quiz do dia: uma pergunta por dia + `/quiz` sob demanda | ✅ pronto |
| 11c | Devolutiva 24h depois, lendo `checagens` | ✅ pronto |
| 11d | Placar do aluno × programa × mercado | ✅ pronto |
| 11e | Currículo: as 5 aulas roteirizadas | ✅ pronto |
| 11f | Carteira de papel, com a taxa descontada | ✅ pronto |

### Duas coisas que a 11b revelou (10/08/2026)

**1. Sinal chega em rajada — o quiz vai passar dias em branco.** Ele só
pergunta sobre sinal de verdade, com no máximo 12h de idade. Em 10/08, com o
rastreador **rodando normalmente**, os 15 sinais do dia saíram todos numa
rodada só, à 01:24; às 21h já fazia 19,7h sem nada cruzar o limiar. O professor
diz que não tem assunto em vez de inventar pergunta. Se incomodar, os botões
são `professor.quiz.idade_maxima_horas` e os limiares dos sinais.

**1b. A devolutiva quase ensinou errado.** A primeira versão dizia, num acerto
de BAIXA, que a taxa "comeria 4% desse ganho" — mas **quem só compra não ganha
com queda**. Hoje o texto diz que acertar a queda serve para *não* comprar, a
menos que você já tenha a moeda ou opere vendido. Os testes passavam; o defeito
só apareceu lendo a mensagem inteira.

**2. Mostrar a aposta do programa ancora a resposta.** A pergunta combinada diz
em que lado o programa apostou — e daí dá para simplesmente copiar. Se o aluno
copiar, o placar "Junior × Programa" mede cópia, não aprendizado. Ficou como
está (era o combinado), mas com uma chave no config:
`professor.quiz.mostrar_aposta_do_programa: false` deixa a medida limpa, ao
custo de uma pergunta mais seca. **Decidir isso antes da 11d**, que é quando o
placar do aluno passa a valer alguma coisa.

---

## O problema que isso resolve

Chega no Telegram:

> 🔻 TRX/USDT — BAIXA fraco
> Score: −0,28 | Regra: rsi
> • RSI 70 — sobrecomprado

Para quem não entende de mercado, isso é ruído. O rastreador mede bem, mas não
ensina nada. A etapa 11 é um segundo programa que pega esses mesmos alertas e os
transforma em **aula sobre o caso real de quem está lendo**.

Metade do trabalho já existe: a conferência em +1h/+24h/+7d já sabe se o alerta
acertou. Não é preciso buscar na web para saber o resultado — só para o *porquê*
(qual notícia derrubou aquilo), que é a parte difícil e fica para depois.

---

## As três peças

### 1. Currículo — um conceito por vez, na ordem certa

Ninguém entende RSI antes de entender o que é tendência. Cada degrau só abre
depois do anterior, e sempre ancorado num alerta real daquele dia.

| Nível | Conceito | Ancorado em |
|---|---|---|
| 1 | preço, variação, volatilidade — por que 2% em 1h é muito e em 7 dias é pouco | os números que já chegam no Telegram |
| 2 | tendência e médias móveis | as EMAs que o programa calcula |
| 3 | RSI e MACD: o que dizem e o que **não** dizem | os alertas reais |
| 4 | por que indicador falha, e por que "acertar" ≠ "ganhar" | o backtest já rodado |
| 5 | risco, taxas, expectativa | a nota de risco da descoberta |

### 2. Quiz antes da resposta — onde o aprendizado acontece

Chega o alerta. **Antes** de explicar qualquer coisa:

> *"TRX/USDT: o programa apostou em queda. E você, acha que em 24h sobe ou cai?"*
> `[ vai subir ]` `[ vai cair ]` `[ não faço ideia ]`

Botões da própria API do Telegram, sem custo. A resposta fica guardada. Vinte e
quatro horas depois o bot volta com o resultado e a explicação.

**Palpite registrado antes do resultado** é o que separa estudar de reconhecer
padrão depois do fato — o autoengano clássico de quem começa.

### 3. Carteira de papel — apostar de mentirinha

Evolução do quiz, ideia do próprio Junior:

| | O que faz | O que ensina |
|---|---|---|
| Palpite | "sobe ou desce?" | se lê a direção do mercado |
| Carteira | "compro R$ 200 de TRX" | se **ganha dinheiro** |

A carteira ensina na pele a lição que o backtest deu na tabela: acertar 6 de 10
e ainda assim estar perdendo, porque as 6 certas subiram 1% e as 4 erradas
caíram 4%.

Reaproveita peça pronta: buscar preço num instante passado já existe, é como a
conferência funciona.

### Placar do aluno contra o do programa

> Semana 3 — Junior: 54% · Programa: 51% · Cara ou coroa: 50%

O programa já se mede desde 09/08/2026. Passa a medir o aluno também, com o
mesmo rigor. Ficar abaixo de 50% também é aula.

> **Corrigido na implementação (10/08/2026): a régua não é 50%.** O `CLAUDE.md`
> registra que comparar com 50% foi exatamente o que produziu a conclusão falsa
> de que "sinais de BAIXA são melhores" — BAIXA só parecia melhor porque o
> mercado caiu no período. A régua implementada é **quantas vezes o preço subiu
> de fato** nas mesmas janelas, e o placar mostra a **vantagem em pontos** sobre
> ela, não só a taxa crua. Acertar 55% quando o preço subiu 55% das vezes é não
> ter acertado nada: bastava responder "sobe" sempre.

---

## Duas armadilhas da carteira de papel

Sem isso, ela mente:

1. **Descontar a taxa.** Toda compra e venda tira ~0,1%. Foi exatamente o que
   separou "acertou 52%" de "perdeu dinheiro" na análise de 09/08.
2. **Não virar arrependimento.** Carteira de papel dá confiança falsa: não tem o
   frio na barriga do dinheiro real e o preço obtido é sempre o ideal. Muita
   gente vai bem no simulado e mal no real por isso. O programa deve lembrar
   disso de vez em quando.

---

## A decisão que muda o projeto

**Professor roteirizado** (aulas escritas, o programa monta com os dados reais —
custo R$ 0, funciona offline) ou **professor com IA** (responde qualquer dúvida,
texto novo sempre — custo mensal, quebra a premissa de custo zero do projeto).

**Recomendado: roteirizado primeiro.** O quiz e o placar, que é onde o
aprendizado realmente acontece, não precisam de IA. Se um dia quiser IA, ela
entra por cima sem refazer nada.

---

## As aulas não são genéricas — e é isso que as torna boas

O currículo ficou em `professor/curriculo.py`, e o que ele ensina em cada nível
é **número medido neste projeto**, não conteúdo de manual:

| Aula | O que ancora |
|---|---|
| 1 | as medianas de movimento: 0,4% em 1h, 2% em 24h, 6% em 7d |
| 2 | a EMA foi **desligada** — acertou 50,7% e depois 45,0% |
| 3 | o MACD é lido ao contrário porque errava de forma consistente |
| 4 | as regras acertam mais e perdem mais dinheiro: −0,008% a −0,128% |
| 5 | a moeda com +1075% etiquetada "risco baixo", e o piso de ±150% |

A aula 4 é a que interessa: ela conta que a taxa de acerto subiu e o dinheiro
piorou, usando o `backtest_v3.csv` desta pasta. Isso não está em curso nenhum,
porque quase nenhum curso mede a própria expectativa.

Cada aula fecha com um alerta real das últimas 24h, quando existe um. Sem
alerta recente, a aula sai igual — só sem o exemplo. Conceito preso a um
exemplo inventado ensina menos que conceito sozinho.

## Arquivos previstos nesta pasta

Ainda não criados — combinados para quando a etapa 11 começar:

| Arquivo | Para quê |
|---|---|
| `glossario.md` | os termos que aparecem nos alertas, em português de gente |
| `duvidas.md` | o Junior escreve a pergunta, o Claude responde ali |
| `diario.md` | "achei que ia subir e caiu" |

---

## Se este repositório um dia virar público

Esta pasta contém anotações pessoais. Antes de abrir o repositório, decidir o
que fazer com ela.
