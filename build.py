"""Gera o site estático em public/ a partir de content/, templates/ e static/.

Uso: python build.py
"""
from __future__ import annotations

import datetime as dt
import json
import re
import shutil
from pathlib import Path

import markdown
import yaml
from jinja2 import Environment, FileSystemLoader, select_autoescape

from scripts.textos import acertar, acertar_itens, teto_do_titulo, titulo_curto

RAIZ = Path(__file__).parent
SAIDA = RAIZ / "public"


# ---------------------------------------------------------------- leitura

def ler_markdown(caminho: Path) -> dict:
    texto = caminho.read_text(encoding="utf-8")
    meta, corpo = {}, texto
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", texto, re.S)
    if m:
        try:
            meta = yaml.safe_load(m.group(1)) or {}
        except yaml.YAMLError as erro:
            raise SystemExit(f"Erro no cabeçalho de {caminho.name}: {erro}\n"
                             "Dica: textos com ':' precisam ficar entre aspas.")
        corpo = m.group(2)
    meta["slug"] = caminho.stem
    meta["corpo_html"] = markdown.markdown(corpo.strip(), extensions=["extra"])
    return meta


def ler_pasta(pasta: str) -> list[dict]:
    p = RAIZ / "content" / pasta
    return [ler_markdown(f) for f in sorted(p.glob("*.md"))] if p.exists() else []


def para_data(valor) -> dt.date | None:
    if isinstance(valor, dt.datetime):
        return valor.date()
    if isinstance(valor, dt.date):
        return valor
    if isinstance(valor, str) and valor:
        return dt.date.fromisoformat(valor[:10])
    return None


# ---------------------------------------------------------------- formatação

def brl(valor) -> str:
    if valor in (None, ""):
        return ""
    s = f"{float(valor):,.2f}"
    return "R$ " + s.replace(",", "X").replace(".", ",").replace("X", ".")


def desconto(p: dict) -> int | None:
    atual, antigo = p.get("preco"), p.get("preco_antigo")
    if atual and antigo and float(antigo) > float(atual):
        return int((1 - float(atual) / float(antigo)) * 100)  # arredonda para baixo, como as lojas
    return None


def data_br(d) -> str:
    d = para_data(d)
    return d.strftime("%d/%m/%Y") if d else ""


# ---------------------------------------------------------------- build

def carregar(retirados: bool = False) -> tuple[dict, list[dict]]:
    """Lê o site.yml e os produtos, já com desconto, categoria e data tratados.

    retirados=True devolve só os que saíram do ar (ativo: false), para a página "oferta encerrada".
    """
    site = yaml.safe_load((RAIZ / "site.yml").read_text(encoding="utf-8"))
    site["url"] = site["url"].rstrip("/")
    categorias = {c["slug"]: c for c in site["categorias"]}
    lojas = {l["slug"]: l for l in site.get("lojas", [])}

    produtos = [p for p in ler_pasta("produtos") if (p.get("ativo", True) is False) == retirados]  # ativo: false = fora do site e do Instagram
    for p in produtos:
        p["data"] = para_data(p.get("data")) or dt.date.today()
        p["visto"] = para_data(p.get("atualizado")) or p["data"]
        p["desconto"] = desconto(p)
        p["cat"] = categorias.get(p.get("categoria"), {"slug": "outros", "nome": "Outros"})
        # números citados nos textos acompanham o preço atual
        p["resumo"] = acertar(p.get("resumo"), p.get("preco"), p["desconto"])
        p["corpo_html"] = acertar(p["corpo_html"], p.get("preco"), p["desconto"])
        p["pros"] = acertar_itens(p.get("pros") or [], p.get("preco"), p["desconto"])
        p["contras"] = acertar_itens(p.get("contras") or [], p.get("preco"), p["desconto"])
        p["com_foto"] = bool(p.get("imagem")) and not str(p["imagem"]).endswith("sem-foto.svg")
        p["loja"] = p.get("loja") or "mercadolivre"
        p["lj"] = lojas.get(p["loja"], {"slug": p["loja"], "nome": p["loja"].title(), "em": f"na {p['loja'].title()}", "hashtag": "achadinhos"})
        p["sem_preco"] = bool(p.get("sem_preco", p["lj"].get("sem_preco", False)))
        if p["lj"].get("instagram") is False:
            p["instagram"] = False   # a loja não permite usar as fotos dela em posts
        if p.get("asin") and p["lj"].get("tag"):
            p["link_afiliado"] = f"https://www.amazon.com.br/dp/{p['asin']}?tag={p['lj']['tag']}"   # tag só no site.yml
        p["codigo"] = p.get("codigo") or p.get("id_ml")  # código para buscar no app da loja
    produtos.sort(key=lambda p: (p["data"], p["slug"]), reverse=True)
    return site, produtos


# foco do Instagram (feed e Reels) vem de content/regras.yml
try:
    REGRAS_FOCO = yaml.safe_load((RAIZ / "content" / "regras.yml").read_text(encoding="utf-8")) or {}
except Exception:
    REGRAS_FOCO = {}


def main() -> None:
    site, produtos = carregar()
    # só mostra no menu as categorias que têm produto
    usadas = {p.get("categoria") for p in produtos}
    todas_categorias = list(site["categorias"])  # a área admin mostra todas
    site["categorias"] = [c for c in site["categorias"] if c["slug"] in usadas]
    por_slug = {p["slug"]: p for p in produtos}

    listas = ler_pasta("listas")
    for lst in listas:
        lst["data"] = para_data(lst.get("data")) or dt.date.today()
        lst["itens"] = [por_slug[s] for s in (lst.get("produtos") or []) if s in por_slug]
        teto = teto_do_titulo(lst["titulo"])
        if teto:   # "até R$ 50" só mostra o que hoje custa até R$ 50
            lst["itens"] = [p for p in lst["itens"] if not p["sem_preco"] and p.get("preco") and float(p["preco"]) <= teto]
        if lst.get("ordem") == "desconto":
            lst["itens"].sort(key=lambda p: -(p["desconto"] or 0))
        elif lst.get("ordem") == "preco":
            lst["itens"].sort(key=lambda p: float(p.get("preco") or 0))
        lst["visto"] = max((p["visto"] for p in lst["itens"]), default=lst["data"])
    listas.sort(key=lambda x: x["data"], reverse=True)
    # lista com menos de 2 produtos à venda sai do menu, do sitemap e do Pinterest; o endereço continua abrindo
    listas_vazias = [lst for lst in listas if len(lst["itens"]) < 2]
    listas = [lst for lst in listas if len(lst["itens"]) >= 2]

    if SAIDA.exists():
        shutil.rmtree(SAIDA)
    shutil.copytree(RAIZ / "static", SAIDA)

    env = Environment(
        loader=FileSystemLoader(RAIZ / "templates"),
        autoescape=select_autoescape(["html"]),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters.update(brl=brl, data_br=data_br, tojson_safe=lambda v: json.dumps(v, ensure_ascii=False).replace("<", "\\u003c"))

    # avisos exigidos por lojas com produto ativo (ex.: Amazon)
    lojas_ativas = {p["loja"] for p in produtos}
    avisos_lojas = [l["aviso"] for l in site.get("lojas", []) if l.get("aviso") and (l.get("tag") or l["slug"] in lojas_ativas)]

    paginas: list[tuple[str, dt.date]] = []   # (endereço, última mudança) para o sitemap
    # muda a cada alteração do CSS, para o navegador não usar a versão antiga em cache
    import hashlib
    versao = hashlib.sha1((RAIZ / "static" / "css" / "style.css").read_bytes()).hexdigest()[:8]

    def render(modelo: str, caminho: str, mudou: dt.date | None = None, indexar: bool = True, **ctx) -> None:
        """caminho é a URL da página, ex.: '' ou 'produto/fone/'. indexar=False: noindex e fora do sitemap."""
        profundidade = caminho.count("/")
        raiz = "../" * profundidade or "./"

        def img(src: str) -> str:
            if not src:
                return raiz + "img/sem-foto.svg"
            return src if src.startswith("http") else raiz + src.lstrip("/")

        html = env.get_template(modelo).render(
            versao=versao, site=site, listas_menu=listas[:4], categorias=site["categorias"], raiz=raiz, img=img,
            canonico=f"{site['url']}/{caminho}", indexar=indexar, avisos_lojas=avisos_lojas, ano=dt.date.today().year, **ctx,
        )
        destino = SAIDA / caminho / "index.html"
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(html, encoding="utf-8")
        if indexar:
            paginas.append((caminho, mudou or dt.date.today()))

    # últimos posts do feed do Instagram, para a pessoa tocar na foto e ir ao produto
    reg_ig = RAIZ / "content" / "instagram-postados.json"
    postados = json.loads(reg_ig.read_text()) if reg_ig.exists() else {}
    por_slug_ig = {p["slug"]: p for p in produtos}
    no_insta = [por_slug_ig[k] for k, v in sorted(postados.items(), key=lambda kv: kv[1]["data"], reverse=True)
                if not k.startswith(("story:", "reel:")) and k in por_slug_ig][:12]
    # página da bio: quem vem do story acha o produto no topo, do mais novo para o mais antigo
    nos_stories = [por_slug_ig[k[6:]] for k, v in sorted(postados.items(), key=lambda kv: kv[1]["data"], reverse=True)
                   if k.startswith("story:") and k[6:] in por_slug_ig][:13]
    # nas vitrines, quem tem foto vem primeiro (a Amazon não permite usar as fotos dela); a ordem por data continua em cada grupo
    vitrine = sorted(produtos, key=lambda p: not p["com_foto"])
    render("index.html", "", no_insta=no_insta, produtos=vitrine, destaques=[p for p in produtos if p.get("destaque")][:3], listas=listas)
    for c in site["categorias"]:
        itens = [p for p in vitrine if p.get("categoria") == c["slug"]]
        render("categoria.html", f"categoria/{c['slug']}/", categoria=c, produtos=itens)
    sufixo = f" | {site['nome']}"
    titulos: set[str] = set()
    for p in produtos:
        relacionados = [o for o in vitrine if o["cat"] is p["cat"] and o is not p][:4]
        listas_do_produto = [lst for lst in listas if p in lst["itens"]]
        # título de até 60 caracteres no Google; se dois ficarem iguais, o segundo ganha mais espaço
        pergunta = ": vale a pena?"
        seo = p["titulo"] + pergunta if len(p["titulo"] + pergunta + sufixo) <= 60 else titulo_curto(p["titulo"], 60 - len(sufixo))
        if seo in titulos:
            seo = titulo_curto(p["titulo"], 80)
        titulos.add(seo)
        render("produto.html", f"produto/{p['slug']}/", mudou=p["visto"], titulo_seo=seo + sufixo, p=p, relacionados=relacionados, listas_do_produto=listas_do_produto)
    for lst in listas:
        render("lista.html", f"lista/{lst['slug']}/", mudou=lst["visto"], lista=lst)
    for lst in listas_vazias:
        render("encerrado.html", f"lista/{lst['slug']}/", indexar=False, titulo=lst["titulo"], tipo="lista", relacionados=vitrine[:8])
    # produto retirado: quem chega por post antigo ou pelo Google vê parecidos em vez de erro 404
    categorias_slug = {c["slug"] for c in site["categorias"]}
    retirados = carregar(retirados=True)[1]
    for p in retirados:
        parecidos = [o for o in vitrine if o.get("categoria") == p.get("categoria")] or vitrine
        render("encerrado.html", f"produto/{p['slug']}/", indexar=False, titulo=p["titulo"], tipo="produto",
               cat=p["cat"] if p.get("categoria") in categorias_slug else None, relacionados=parecidos[:8])
    render("sobre.html", "sobre/")
    render("privacidade.html", "privacidade/")
    from scripts.blog import artigos as ler_artigos
    artigos = ler_artigos()
    for a in artigos:
        a["data"] = para_data(a["data"])
    render("blog.html", "blog/", mudou=max((a["data"] for a in artigos), default=None), artigos=artigos)
    for i, a in enumerate(artigos):
        render("artigo.html", f"blog/{a['slug']}/", mudou=a["data"], artigo=a, outros=(artigos[i + 1:] + artigos[:i])[:3],
               titulo_seo=a["titulo"] + sufixo if len(a["titulo"] + sufixo) <= 60 else titulo_curto(a["titulo"], 65))
    render("busca.html", "busca/", produtos=vitrine)
    contagem = {c["slug"]: sum(1 for p in produtos if p.get("categoria") == c["slug"]) for c in site["categorias"]}
    render("links.html", "links/", listas=listas, total=len(produtos), contagem=contagem, no_insta=no_insta, nos_stories=nos_stories)

    # admin: config do CMS gerada a partir do site.yml
    (SAIDA / "admin" / "config.yml").write_text(
        env.get_template("admin-config.yml").render(site={**site, "categorias": todas_categorias}), encoding="utf-8"
    )

    # imagens dos posts do Instagram (public/ig/<slug>.jpg)
    from scripts.instagram import gerar_card, gerar_story
    for p in produtos:
        card = SAIDA / "ig" / f"{p['slug']}.jpg"
        gerar_card(p, site, card)
        gerar_story(p, site, card, SAIDA / "ig" / f"story-{p['slug']}.jpg")

    # Reels (public/reels/<slug>.mp4): só os próximos da fila que foram bem na pontuação
    from scripts.reel import gerar_reel
    reg = json.loads((RAIZ / "content" / "instagram-postados.json").read_text()) if (RAIZ / "content" / "instagram-postados.json").exists() else {}
    fila = [p for p in produtos if p.get("feed", True) is not False and p.get("instagram", True) is not False and f"reel:{p['slug']}" not in reg]
    # mesma ordem que scripts/instagram.py usa para escolher o próximo Reel (foco, destaque, mais recente, pontos)
    fila.sort(key=lambda p: (p.get("categoria") not in REGRAS_FOCO.get("instagram_foco", []), not p.get("destaque"),
                             -p["data"].toordinal(), -(p.get("pontos") or p.get("desconto") or 0), p["slug"]))
    for p in fila[:6]:
        gerar_reel(SAIDA / "ig" / f"story-{p['slug']}.jpg", SAIDA / "reels" / f"{p['slug']}.mp4")

    # Reel do dia com gancho (public/reels/serie.json); se falhar, o Instagram usa o Reel de produto
    try:
        from scripts.serie import gerar as gerar_serie
        gerar_serie(produtos, site, SAIDA / "reels")
    except Exception as erro:
        print(f"  aviso: série do dia não gerada: {erro}")

    # lista de produtos para o gerador de oferta (admin/gerador.html)
    (SAIDA / "admin" / "produtos.json").write_text(json.dumps([{
        "slug": p["slug"], "titulo": p["titulo"], "categoria": p.get("categoria"), "loja": p["loja"],
        "preco": p.get("preco"), "preco_antigo": p.get("preco_antigo"), "link": p.get("link_afiliado"),
        "codigo": p.get("codigo"), "resumo": p.get("resumo"), "imagem": p.get("imagem"),
        "pagina": f"{site['url']}/produto/{p['slug']}/"} for p in produtos], ensure_ascii=False), encoding="utf-8")

    from scripts.instagram import gerar_pin_lista, gerar_pin_produto
    for lst in listas:
        gerar_pin_lista(lst, site, SAIDA / "pin" / f"{lst['slug']}.jpg")
    for p in produtos:
        gerar_pin_produto(p, site, SAIDA / "pin" / f"produto-{p['slug']}.jpg")
    from scripts.pinterest_rss import gerar as gerar_feeds
    print("  feeds do Pinterest:", gerar_feeds(produtos, retirados, site, SAIDA / "feed"))
    regras = yaml.safe_load((RAIZ / "content" / "regras.yml").read_text(encoding="utf-8"))
    (SAIDA / "admin" / "regras.json").write_text(json.dumps(regras, ensure_ascii=False), encoding="utf-8")
    from scripts.pinterest import gerar_csv
    (SAIDA / "admin" / "pinterest-pins.csv").write_text(gerar_csv([p for p in produtos if p.get("instagram", True) is not False], listas, site), encoding="utf-8")

    urls = "\n".join(
        f"  <url><loc>{site['url']}/{c}</loc><lastmod>{mudou.isoformat()}</lastmod></url>" for c, mudou in paginas
    )
    (SAIDA / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{urls}\n</urlset>\n",
        encoding="utf-8",
    )
    regras = "Disallow: /\n" if site.get("prototipo") else "Disallow: /admin/\nDisallow: /painel/\n"
    (SAIDA / "robots.txt").write_text(
        f"User-agent: *\n{regras}\nSitemap: {site['url']}/sitemap.xml\n", encoding="utf-8"
    )

    print(f"Site gerado em {SAIDA}: {len(paginas)} páginas, {len(produtos)} produtos, {len(listas)} listas, {len(produtos)} imagens de post.")


if __name__ == "__main__":
    main()
