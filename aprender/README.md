# Aprender — o bot professor (etapa 11)

Esta pasta é **pessoal do Junior** e **não faz parte do programa**. Nada aqui é
importado por `rastreador/`, nada aqui é varrido pelos testes, e nada aqui pode
quebrar o `rodar.bat`. É o motivo de o repositório ser privado.

Última atualização: 09/08/2026 — desenho combinado, nada construído ainda.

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
