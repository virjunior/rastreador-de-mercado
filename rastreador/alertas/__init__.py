"""Envio e controle de alertas (etapa 5).

    telegram.py  - conversa com a API do bot
    formato.py   - monta o texto de cada mensagem
    filtro.py    - silencio noturno

O cooldown por ativo e o teto diario ficam em principal.py, porque agem antes,
na hora de gravar o alerta.
"""
