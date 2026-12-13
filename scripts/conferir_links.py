"""Abre o link de afiliado de cada produto e lê o que a pessoa vê ao clicar: está à venda? por quanto?

O link meli.la cai no perfil da Achadoteca com o produto em destaque. Quando o anúncio acabou, o próprio
Mercado Livre escreve ali "Anúncio finalizado" / "Anúncio pausado" etc. (classe poly-component__paused).
A busca do painel (AC.precos) não serve para isso: ela acha outro anúncio de título parecido.

  python scripts/conferir_links.py saida.json   -> só lê e grava o resultado, não muda nada
A rotina_local.py usa ler() com o Edge da automação já aberto.
"""
from __future__ import annotations

import datetime as dt
import json
import random
import re
import sys
from pathlib import Path

PASTA = Path(__file__).resolve().parent.parent / "content" / "produtos"

JS = r"""() => {
  const num = e => { if (!e) return null;
    const f = e.querySelector('[data-andes-money-amount-fraction]'), c = e.querySelector('[data-andes-money-amount-cents]');
    return f ? parseFloat(f.textContent.replace(/\D/g, '') + '.' + (c ? c.textContent.replace(/\D/g, '') : '0')) : null; };
  const a = [...document.querySelectorAll('a')].find(x => /^ir para produto/i.test(x.innerText.trim()));
  if (!a) return null;
  let c = a.closest('.poly-content') || a.parentElement;
  const aviso = c.querySelector('.poly-component__paused');
  const card = c.closest('.poly-card') || c.parentElement;
  const t = card.querySelector('.poly-component__title') || card.querySelector('img[alt]');
  const parc = c.querySelector('.poly-price__installments');
  const outros = parc && /outros meios/i.test(parc.innerText) ? num(parc.querySelector('[data-andes-money-amount]')) : null;
  return {titulo: t ? (t.innerText || t.alt || '').trim() : '', aviso: aviso ? aviso.innerText.trim() : '',
          preco: num(c.querySelector('.poly-price__current [data-andes-money-amount]')), outros,
          de: num(c.querySelector('s[data-andes-money-amount]')), url: a.href.split(/[?#]/)[0]};
}"""


def campo(txt: str, nome: str) -> str:
    m = re.search(rf"^{nome}: *(.*)$", txt, re.M)
    return m.group(1).strip().strip("'\"") if m else ""


def ativos() -> list[dict]:
    out = []
    for f in sorted(PASTA.glob("*.md")):
        t = f.read_text(encoding="utf-8")
        if campo(t, "loja") == "mercadolivre" and campo(t, "ativo") != "false" and campo(t, "link_afiliado"):
            out.append({"s": f.stem, "t": campo(t, "titulo"), "preco": float(campo(t, "preco") or 0), "link": campo(t, "link_afiliado")})
    return out


def ler(contexto, itens: list[dict], avisar=lambda m: None) -> list[dict]:
    """Devolve os itens com 'lido' (dict do JS, ou None quando a página não mostrou o produto)."""
    pg = contexto.new_page()
    try:
        for n, it in enumerate(itens, 1):
            it["lido"], it["vazio"] = None, False
            for _ in range(2):
                try:
                    pg.goto(it["link"], wait_until="domcontentloaded", timeout=45000)
                    pg.wait_for_function("() => [...document.querySelectorAll('a')].some(x => /^ir para produto/i.test(x.innerText.trim()))", timeout=12000)
                    it["lido"] = pg.evaluate(JS)
                    break
                except Exception as erro:
                    it["falha"] = f"{type(erro).__name__} em {pg.url.split('?')[0]}"
                    if any(x in pg.url for x in ("/login", "/gz/", "captcha", "verification")):
                        raise SystemExit("O Mercado Livre pediu login ou verificação. Faça isso no Edge e rode de novo.")
                    # o link leva ao perfil vazio quando o anúncio foi apagado
                    it["vazio"] = "/social/" in pg.url and "perfil ainda está vazio" in pg.inner_text("body")
                    pg.wait_for_timeout(4000)
            if n % 10 == 0:
                avisar(f"  {n}/{len(itens)} links abertos")
            pg.wait_for_timeout(random.randint(1500, 3500))
    finally:
        pg.close()
    return itens


def trocar(txt: str, nome: str, valor: str) -> str:
    linha = f"{nome}: {valor}"
    if re.search(rf"^{nome}:", txt, re.M):
        return re.sub(rf"^{nome}:.*$", lambda _: linha, txt, count=1, flags=re.M)
    return txt.replace("\ndata:", f"\n{linha}\ndata:", 1)


def brl(v: float) -> str:
    return "R$ " + f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def aplicar(itens: list[dict]) -> list[str]:
    """Retira o que não está à venda e corrige o preço pelo do anúncio. Devolve as linhas do resumo."""
    fora = [i for i in itens if (i["lido"] and i["lido"]["aviso"]) or (not i["lido"] and i.get("vazio"))]
    lidos = [i for i in itens if i["lido"]]
    if len(lidos) < len(itens) * 0.5 or len(fora) > max(5, len(itens) * 0.4):
        raise SystemExit(f"{len(lidos)} de {len(itens)} links lidos e {len(fora)} fora do ar: parece falha da página. Nada foi alterado.")
    hoje, linhas, mudou, estranho = dt.date.today().isoformat(), [], 0, []
    for i in itens:
        f = PASTA / f"{i['s']}.md"
        t = f.read_text(encoding="utf-8")
        if i in fora:
            motivo = i["lido"]["aviso"] if i["lido"] else "link sem produto"
            f.write_text(trocar(t, "ativo", "false"), encoding="utf-8")
            linhas.append(f"  RETIRADO ({motivo}): {i['s']}")
            continue
        if not i["lido"]:
            continue   # não deu para ler: fica como está, e a data antiga segura os posts
        # vale o preço para qualquer forma de pagamento; o do Pix, quando existe, é menor
        novo = i["lido"]["outros"] or i["lido"]["preco"]
        antigo = float(campo(t, "preco") or 0)
        if not novo or (antigo and not antigo / 3 <= novo <= antigo * 3):
            estranho.append(f"  PREÇO ESTRANHO, não alterei {i['s']}: {antigo:g} -> {novo}")
            continue
        t = trocar(t, "atualizado", f"'{hoje}'")
        if novo != antigo:
            t = trocar(t, "preco", f"{novo:g}")
            mudou += 1
        de = i["lido"]["de"]
        if de and de > novo:
            t = trocar(t, "preco_antigo", f"{de:g}")
        else:
            t = re.sub(r"^preco_antigo:.*\n", "", t, count=1, flags=re.M)
        # o resumo cita o preço: acompanha o valor novo
        t = re.sub(r"^(resumo:.*? por )R\$ ?[\d.]+(?:,\d{2})?", lambda m: m.group(1) + brl(novo), t, count=1, flags=re.M)
        # idem para a linha "N% abaixo do preço de referência"
        pct = int((1 - novo / de) * 100) if de and de > novo else 0
        t = re.sub(r"^- ['\"]?\d+% abaixo do preço de referência.*\n",
                   f"- {pct}% abaixo do preço de referência do anúncio\n" if pct >= 5 else "", t, count=1, flags=re.M)
        f.write_text(t, encoding="utf-8")
    return [f"Links: {len(lidos)} de {len(itens)} lidos, {mudou} preços alterados, {len(fora)} retirados."] + linhas + estranho


if __name__ == "__main__":
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.connect_over_cdp("http://localhost:9222")
        r = ler(b.contexts[0], ativos(), lambda m: print(m, flush=True))
    Path(sys.argv[1]).write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
