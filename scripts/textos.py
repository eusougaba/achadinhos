"""Mantém os textos dos produtos de acordo com o preço atual.

A rotina atualiza preco e preco_antigo todo dia, mas os textos citam números escritos no cadastro
("47% de desconto", "por menos de R$ 100"). Aqui esses números são recalculados a cada build,
para o site e as legendas não prometerem um desconto que não existe mais.
"""
from __future__ import annotations

import math
import re

DESCONTO_MIN = 5      # abaixo disso não vale citar o desconto
_REAIS = r"R\$ ?(\d{1,3}(?:\.\d{3})+(?:,\d{2})?|\d+(?:,\d{2})?)"


def _num(txt: str) -> float:
    return float(txt.replace(".", "").replace(",", "."))


def _teto(preco: float) -> str:
    """Próxima dezena acima do preço: 114,90 vira 'R$ 120'."""
    return f"R$ {(math.floor(preco / 10) + 1) * 10}"


def acertar(texto: str, preco, desconto) -> str:
    """Corrige porcentagens e 'menos de R$ X' citados no texto."""
    if not texto or not preco:
        return texto
    preco, desconto = float(preco), int(desconto or 0)
    if desconto >= DESCONTO_MIN:
        texto = re.sub(r"\d+%(?= (?:de desconto|abaixo do preço))", f"{desconto}%", texto)
        texto = re.sub(r"([Dd]esconto (?:de |pequeno \())\d+%", lambda m: f"{m[1]}{desconto}%", texto)
    else:
        texto = re.sub(r",? com \d+% de desconto(?: no Pix)?", "", texto)
        texto = re.sub(r" e está com desconto hoje", "", texto)
    texto = re.sub(r"((?:menos|abaixo) de )" + _REAIS,
                   lambda m: m[0] if _num(m[2]) > preco else m[1] + _teto(preco), texto)
    texto = re.sub(r"pouco mais de " + _REAIS,
                   lambda m: m[0] if _num(m[1]) <= preco <= _num(m[1]) * 1.15 else f"menos de {_teto(preco)}", texto)
    return re.sub(r"; em outros meios sai " + _REAIS, "", texto)


def acertar_itens(itens: list[str], preco, desconto) -> list[str]:
    """Prós e contras: sem desconto relevante, o item que só fala dele sai da lista."""
    if preco and int(desconto or 0) < DESCONTO_MIN:
        itens = [x for x in itens if not re.match(r"(?:\d+% (?:de desconto|abaixo do preço)|(?:O )?desconto )", x, re.I)]
    return [acertar(x, preco, desconto) for x in itens]


def titulo_curto(titulo: str, limite: int) -> str:
    """Corta o título em uma palavra inteira, sem deixar preposição ou pontuação no fim."""
    titulo = " ".join(str(titulo).split())
    if len(titulo) <= limite:
        return titulo
    corte = titulo[: limite + 1].rsplit(" ", 1)[0]
    while True:
        novo = re.sub(r"(?:\s+(?:de|da|do|das|dos|e|com|para|em|no|na|a|o|\+|-|\d))$|[\s,;:.+(&-]+$", "", corte, flags=re.I)
        if novo == corte:
            return corte
        corte = novo


def teto_do_titulo(titulo: str) -> float | None:
    """'Presentes até R$ 100' -> 100.0; None quando o título não promete preço."""
    m = re.search(r"até " + _REAIS, titulo or "", re.I)
    return _num(m[1]) if m else None
