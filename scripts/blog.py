"""Artigos do blog (Holo) como páginas próprias do site.

O Holo entrega os artigos dentro de um script que só aparece com JavaScript. Aqui o build lê esse
script, limpa o HTML e devolve os artigos para virarem /blog/<slug>/, com título, descrição e sitemap.
Sem internet, usa a cópia em content/blog.json (atualize com: python -m scripts.blog).
"""
from __future__ import annotations

import html
import json
import re
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

COPIA = Path(__file__).resolve().parent.parent / "content" / "blog.json"
URL = "https://prod-api-holo-ai.fly.dev/public/seo/embed/b489df2c-c7a4-4f0d-9b71-b48b31930834.js"
TAGS = {"p", "h2", "h3", "h4", "ul", "ol", "li", "strong", "em", "b", "i", "br", "blockquote",
        "table", "thead", "tbody", "tr", "th", "td", "a"}
SOME = {"script", "style", "iframe", "object", "svg", "h1"}   # h1 repete o título da página

# o texto vem do Holo; aqui corrigimos o que não é verdade (os produtos são pesquisados, não testados)
TROCAS = {"A gente testa, compara e separa": "A gente pesquisa, compara e separa"}


class _Limpa(HTMLParser):
    """Deixa passar só marcação de texto; atributos caem, menos href http(s) dos links."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.saida, self.fora = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in SOME:
            self.fora += 1
        elif tag in TAGS and not self.fora:
            href = dict(attrs).get("href") or ""
            if tag == "a":
                ok = re.match(r"https?://|/(?!/)", href)
                self.saida.append(f'<a href="{html.escape(href)}" rel="noopener nofollow">' if ok else "<a>")
            else:
                self.saida.append(f"<{tag}>")

    def handle_endtag(self, tag):
        if tag in SOME:
            self.fora = max(0, self.fora - 1)
        elif tag in TAGS and tag != "br" and not self.fora:
            self.saida.append(f"</{tag}>")

    def handle_data(self, data):
        if not self.fora:
            self.saida.append(html.escape(data, quote=False))


def limpar(conteudo: str) -> str:
    for de, para in TROCAS.items():
        conteudo = conteudo.replace(de, para)
    p = _Limpa()
    p.feed(conteudo)
    p.close()
    return "".join(p.saida).strip()


def _ler(js: str) -> list[dict]:
    inicio = re.search(r"HOLO_ARTICLES\s*=\s*", js)
    brutos, _ = json.JSONDecoder().raw_decode(js[inicio.end():])
    artigos = []
    for a in brutos:
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", a.get("slug") or "") or not a.get("title"):
            continue
        img = a.get("imageUrl") or ""
        artigos.append({"slug": a["slug"], "titulo": a["title"], "descricao": a.get("excerpt") or "",
                        "data": a["isoDate"][:10], "imagem": img if img.startswith("https://") else "",
                        "html": limpar(a.get("content") or "")})
    return artigos


def artigos() -> list[dict]:
    """Junta os artigos do Holo com a cópia guardada; falha de rede não derruba o build."""
    guardados = json.loads(COPIA.read_text(encoding="utf-8")) if COPIA.exists() else []
    try:
        pedido = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
        novos = _ler(urllib.request.urlopen(pedido, timeout=30).read().decode("utf-8"))
    except Exception as erro:
        print(f"  aviso: blog lido da cópia guardada ({erro})")
        novos = []
    # o que está no ar no Holo manda; a cópia só entra quando ele não responde
    return sorted(novos or guardados, key=lambda a: (a["data"], a["slug"]), reverse=True)


if __name__ == "__main__":
    lista = artigos()
    COPIA.write_text(json.dumps(lista, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(lista)} artigos guardados em {COPIA}")
