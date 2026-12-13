"""Feeds RSS para o Pinterest criar os pins sozinho (um feed por pasta).

O build grava public/feed/pinterest-<pasta>.xml. No Pinterest, cada feed é ligado uma vez a uma pasta
(Configurações > Criar pins em massa > Publicação automática > Conectar feed RSS) e os itens novos viram pins.
Regras do Pinterest: RSS 2.0, link sempre no domínio reivindicado, imagem em <enclosure>. Uma imagem por item,
porque ele cria um pin para cada imagem que encontrar.

Ritmo: no máximo POR_DIA itens novos por pasta por dia. A data de cada item sai da ordem de cadastro,
sem guardar estado: produto retirado continua contando, então a fila não anda para trás nem dispara de uma vez.
"""
from __future__ import annotations

import datetime as dt
import re
from email.utils import format_datetime
from pathlib import Path
from xml.sax.saxutils import escape

from scripts.instagram import AVISO_PRECO, SELO, _sem_acento

INICIO = dt.date(2026, 12, 13)
POR_DIA = 3
UTM = "?utm_source=pinterest&utm_medium=social&utm_campaign=feed"

# pasta: (nome sugerido no Pinterest, palavras-chave da descrição)
PASTAS = {
    "cabelo": ("Cabelo: secadores, escovas e cuidados", "Achadinhos de cabelo: secador, escova secadora, prancha e cuidados."),
    "pele": ("Skincare e autocuidado", "Achadinhos de skincare: sérum, protetor solar, hidratante e autocuidado."),
    "maquiagem-perfumes": ("Maquiagem, unhas e perfumes", "Achadinhos de maquiagem, unhas e perfume feminino."),
    "moda": ("Moda feminina: achadinhos", "Achadinhos de moda feminina: bolsas, calçados, relógios e looks."),
    "casa": ("Casa e cozinha organizadas", "Achadinhos para casa e cozinha: organização, utensílios e decoração."),
}
# o primeiro que casar decide; o que sobra de beleza é pele
_BELEZA = [("pele", r"depilador|protetor|serum|creme facial"),
           ("cabelo", r"cabelo|secador|escova (sec|rot|alis|model)|prancha|chapinha|modelador|capilar|shampoo|condicionador"),
           ("maquiagem-perfumes", r"maquiagem|batom|cilios|esmalte|pince(l|is)|perfume|sombra|blush|\bbase\b|corretivo|unhas?\b")]


def pasta(p: dict) -> str | None:
    cat = p.get("categoria")
    if cat in ("moda", "casa"):
        return cat
    if cat != "beleza":
        return None
    titulo = _sem_acento(p["titulo"]).lower()
    return next((nome for nome, padrao in _BELEZA if re.search(padrao, titulo)), "pele")


def agenda(produtos: list[dict]) -> dict[str, dt.date]:
    """Dia em que cada produto entra no feed da pasta dele. Recebe ativos e retirados."""
    dias: dict[str, dt.date] = {}
    ultimo: dict[str, tuple[dt.date, int]] = {}
    for p in sorted(produtos, key=lambda p: (p["data"], p["slug"])):
        nome = pasta(p)
        if not nome or not pode(p):
            continue
        dia, usados = ultimo.get(nome, (INICIO, 0))
        if p["data"] > dia:
            dia, usados = p["data"], 0
        elif usados >= POR_DIA:
            dia, usados = dia + dt.timedelta(days=1), 0
        ultimo[nome] = (dia, usados + 1)
        dias[p["slug"]] = dia
    return dias


def pode(p: dict) -> bool:
    """Só produto com foto e preço liberados pela loja (a Amazon não permite usar as fotos dela)."""
    return p["com_foto"] and not p["sem_preco"] and p.get("instagram", True) is not False


def _corta(texto: str, limite: int) -> str:
    texto = " ".join(texto.split())
    return texto if len(texto) <= limite else texto[: limite - 1].rsplit(" ", 1)[0] + "…"


def gerar(ativos: list[dict], retirados: list[dict], site: dict, saida: Path, hoje: dt.date | None = None) -> dict[str, int]:
    """Grava os feeds e devolve quantos itens cada um tem hoje. As imagens precisam existir em public/pin/."""
    hoje = hoje or dt.date.today()
    # quem saiu do ar antes de o feed existir não ocupa lugar na fila
    fila = agenda(ativos + [p for p in retirados if p["visto"] > INICIO])
    base, publico, contagem = site["url"], saida.parent, {}
    saida.mkdir(parents=True, exist_ok=True)
    for nome, (titulo_pasta, chaves) in PASTAS.items():
        itens = [p for p in ativos if pasta(p) == nome and p["slug"] in fila and fila[p["slug"]] <= hoje]
        itens.sort(key=lambda p: (fila[p["slug"]], p["slug"]), reverse=True)
        xml = []
        for p in itens[:100]:
            endereco = f"{base}/produto/{p['slug']}/"
            # o preço fica só na arte, com a data: o texto do pin não se atualiza depois de publicado
            resumo = re.sub(r",? por (?:menos de )?R\$ ?\d[\d.]*(?:,\d{2})?", "", p.get("resumo") or p["titulo"])
            resumo = re.sub(r",? com \d+% de desconto(?: no Pix)?", "", resumo).rstrip(" .,") + "."
            descricao = _corta(f"{resumo} {chaves} {SELO}. {AVISO_PRECO}", 500)
            tamanho = (publico / "pin" / f"produto-{p['slug']}.jpg").stat().st_size
            data = format_datetime(dt.datetime.combine(fila[p["slug"]], dt.time(10), dt.timezone.utc))
            xml.append(f"  <item>\n    <title>{escape(_corta(p['titulo'], 100))}</title>\n"
                       f"    <link>{escape(endereco + UTM)}</link>\n"
                       f"    <guid isPermaLink=\"false\">{escape(endereco)}</guid>\n"
                       f"    <description>{escape(descricao)}</description>\n    <pubDate>{data}</pubDate>\n"
                       f"    <enclosure url=\"{base}/pin/produto-{p['slug']}.jpg\" length=\"{tamanho}\" type=\"image/jpeg\"/>\n  </item>")
        (saida / f"pinterest-{nome}.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0">\n<channel>\n'
            f"  <title>{escape(site['nome'])}: {escape(titulo_pasta)}</title>\n  <link>{base}/</link>\n"
            f"  <description>{escape(chaves)}</description>\n  <language>pt-BR</language>\n"
            + "\n".join(xml) + "\n</channel>\n</rss>\n", encoding="utf-8")
        contagem[nome] = len(itens)
    return contagem
