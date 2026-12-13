"""Responde comentários do Instagram que pedem o link (substitui o ManyChat).

  python3 scripts/comentarios.py ver      -> só lista os comentários e quais pediriam resposta (não envia nada)
  python3 scripts/comentarios.py          -> responde por DM (resposta privada) e no comentário

Primeira execução: marca os comentários que já existem como vistos, sem responder (evita repetir o que foi feito à mão).
Resposta privada: o Instagram só permite 1 por comentário e até 7 dias depois dele.

Respostas aos stories: quem responde um story pedindo o link recebe a página do produto, uma vez por mensagem
e só dentro das 24 horas que o Instagram permite. Liga e desliga em content/regras.yml (responder_stories).
O repositório é público: nome e texto das mensagens particulares nunca vão para o log.
"""
from __future__ import annotations

import datetime as dt
import json
import random
import re
import sys
import time
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import instagram as ig_mod  # noqa: E402
from instagram import ErroInstagram, chamar, id_da_conta, REGISTRO, RAIZ  # noqa: E402

ESTADO = RAIZ / "content" / "comentarios-respondidos.json"
PEDIDO = re.compile(
    r"\b(link|links|quero|eu quero|preco|valor|quanto|onde|comprar|compro|manda|mande|passa|passe|"
    r"me envia|envia|cade|adorei|amei|interessad[oa])\b")
MAX_POR_RODADA = 10
PUBLICAS = ["Te enviei por DM! 💛", "Mandei no seu direct 💛", "Link no seu direct! 🛍️", "Enviei por mensagem 💛"]


def norm(t: str) -> str:
    t = unicodedata.normalize("NFD", t.lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def mapa_midias() -> dict[str, str]:
    """id da mídia -> slug do produto ('' para Reels avulsos; vários separados por vírgula na série do dia)."""
    reg = json.loads(REGISTRO.read_text()) if REGISTRO.exists() else {}
    out = {}
    for k, v in reg.items():
        if k.startswith("story:"):
            continue
        slug = ",".join(v["slugs"]) if v.get("slugs") else (k.split("reel:", 1)[1] if k.startswith("reel:") else k)
        out[str(v["midia"])] = "" if slug.startswith("avulso-") else slug
    return out


def comentarios(ig: str, midia: str) -> list[dict]:
    r = chamar("GET", f"{midia}/comments", fields="id,text,username,timestamp", limit=50)
    return r.get("data", [])


def mapa_stories() -> dict[str, tuple[str, dt.datetime]]:
    """id do story -> (slug do produto, quando saiu)."""
    reg = json.loads(REGISTRO.read_text()) if REGISTRO.exists() else {}
    return {str(v["midia"]): (k.split(":", 1)[1], dt.datetime.strptime(v["data"], "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc))
            for k, v in reg.items() if k.startswith("story:")}


def _quando(texto: str) -> dt.datetime:
    return dt.datetime.fromisoformat(texto.replace("+0000", "+00:00"))


def pedidos_dos_stories(conversas: list[dict], minha: str, ig: str, estado: dict, agora: dt.datetime) -> list[dict]:
    """Última mensagem de cada conversa, quando é uma resposta a story pedindo o link e ainda dá para responder."""
    stories = mapa_stories()
    fila = []
    for conv in conversas:
        msgs = sorted((conv.get("messages") or {}).get("data", []), key=lambda m: m["created_time"], reverse=True)
        if not msgs:
            continue
        m = msgs[0]
        de = m.get("from") or {}
        if not de.get("id") or de.get("username") == minha or str(de["id"]) == ig:
            continue   # a última palavra já foi nossa
        quando = _quando(m["created_time"])
        original = ((m.get("story") or {}).get("reply_to") or {})
        if f"msg:{m['id']}" in estado or agora - quando > dt.timedelta(hours=23) or not original:
            continue
        if not PEDIDO.search(norm(m.get("message") or "")):
            continue
        slug = stories.get(str(original.get("id")), ("", None))[0]
        fila.append({"id": m["id"], "para": str(de["id"]), "slug": slug})
    return fila


def responder_stories(ig: str, minha: str, base: str, estado: dict, ver: bool) -> None:
    try:
        conversas = chamar("GET", f"{ig}/conversations", platform="instagram", limit=25,
                           fields="updated_time,messages.limit(5){id,created_time,from,message,story}").get("data", [])
    except ErroInstagram as e:
        print(f"Respostas aos stories: não consegui ler as mensagens ({str(e)[:200]})")
        return
    fila = pedidos_dos_stories(conversas, minha, ig, estado, dt.datetime.now(dt.timezone.utc))
    print(f"Respostas aos stories: {len(conversas)} conversas, {len(fila)} pedindo o link.")
    if ver:
        return
    for f in fila[:MAX_POR_RODADA]:
        chave = f"msg:{f['id']}"
        try:
            chamar("POST", f"{ig}/messages", recipient=json.dumps({"id": f["para"]}),
                   message=json.dumps({"text": mensagem(base, f["slug"], "")}))
            estado[chave] = {"status": "dm", "data": time.strftime("%Y-%m-%d %H:%M")}
            print(f"  link enviado ({f['slug'] or 'links'})")
        except ErroInstagram as e:
            # uma tentativa só: se o Instagram recusou, insistir não ajuda e pode parecer spam
            estado[chave] = {"status": "falhou", "erro": str(e)[:200], "data": time.strftime("%Y-%m-%d %H:%M")}
            print(f"  FALHOU: {str(e)[:200]}")
        time.sleep(4)


UTM = "?utm_source=instagram&utm_medium=dm&utm_campaign=quero"   # o Google Analytics mostra quem veio das mensagens


def mensagem(site_url: str, slug: str, nome: str) -> str:
    if "," in slug:
        paginas = "\n".join(f"{i}. {site_url}/produto/{s}/{UTM}" for i, s in enumerate(slug.split(","), 1))
        inicio = f"Aqui estão os achadinhos do vídeo:\n{paginas}"
    else:
        inicio = "Aqui está o achadinho: " + (f"{site_url}/produto/{slug}/{UTM}" if slug else f"{site_url}/links/{UTM}")
    return (f"Oi{', ' + nome if nome else ''}! 💛 {inicio}\n\n"
            "É só tocar no botão da loja, na página do produto.\n\n"
            f"⚠️ {ig_mod.AVISO_PRECO}\n{ig_mod.SELO}. {ig_mod.AVISO_AFILIADO}\n\n"
            "Quer receber os próximos antes de todo mundo? O canal de ofertas está no link da bio.")


def main(ver: bool) -> None:
    import yaml
    site = yaml.safe_load((RAIZ / "site.yml").read_text(encoding="utf-8"))
    base = site["url"].rstrip("/")
    ig = id_da_conta()
    minha = chamar("GET", ig, fields="username").get("username", "")
    midias = mapa_midias()
    primeira = not ESTADO.exists()
    estado = json.loads(ESTADO.read_text()) if ESTADO.exists() else {}
    recentes = chamar("GET", f"{ig}/media", fields="id,timestamp,comments_count", limit=30).get("data", [])
    if ver:
        import hashlib
        print('token:', ig_mod.descrever_token(), 'impressão', hashlib.sha256(ig_mod.token().encode()).hexdigest()[:8])
        try:
            print('  link da bio:', chamar('GET', 'me', fields='website').get('website', '(vazio)'))
        except ErroInstagram as e:
            print('  link da bio: ERRO', str(e)[:200])
        # diagnóstico das mensagens: só contagens e erros, nunca nome ou texto
        for rotulo, caminho, extra in [
                ("me/conversations", "me/conversations", {"platform": "instagram"}),
                ("sem platform", "me/conversations", {}),
                ("pasta de pedidos", "me/conversations", {"platform": "instagram", "folder": "other"}),
                ("permissões", "me/permissions", {}),
                ("webhooks", "me/subscribed_apps", {})]:
            try:
                r = chamar("GET", caminho, **extra)
                dados = r.get("data", [])
                print(f"  {rotulo}: {len(dados)} itens", [d for d in dados if "permission" in d] or "")
            except ErroInstagram as e:
                print(f"  {rotulo}: ERRO {str(e)[:250]}")
        for m in recentes[:1]:
            print('  bruto:', json.dumps(chamar('GET', f"{m['id']}/comments", fields='id,timestamp'), ensure_ascii=False)[:400])
        try:
            r = chamar('GET', f'{ig}/conversations', platform='instagram', limit=1)
            print('  mensagens (permissão): OK', len(r.get('data', [])), 'conversas')
        except ErroInstagram as e:
            print('  mensagens (permissão): ERRO', str(e)[:300])
        try:
            r = chamar('GET', recentes[0]['id'], fields='comments{id}')
            print('  comments{} no post:', json.dumps(r, ensure_ascii=False)[:300])
        except ErroInstagram as e:
            print('  comments{} ERRO', str(e)[:300])
        for m in recentes[:8]:
            print(f"mídia {m['id']} {m.get('timestamp')} comentários={m.get('comments_count')}")
            try:
                print('  leitura:', len(comentarios(ig, m['id'])), 'comentários')
            except ErroInstagram as e:
                print('  erro:', e)
    regras = yaml.safe_load((RAIZ / "content" / "regras.yml").read_text(encoding="utf-8")) or {}
    if ver or regras.get("responder_stories"):
        responder_stories(ig, minha, base, estado, ver)
    corte = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=6)
    fila = []
    for m in recentes:
        for c in comentarios(ig, m["id"]):
            if c["id"] in estado or c.get("username") == minha:
                continue
            quando = dt.datetime.fromisoformat(c["timestamp"].replace("+0000", "+00:00"))
            pede = bool(PEDIDO.search(norm(c.get("text") or "")))
            print(f"[{m['id']}] comentário {c['id']} -> {'PEDE LINK' if pede else 'ignora'}")
            if primeira:
                estado[c["id"]] = {"status": "base", "data": time.strftime("%Y-%m-%d %H:%M")}
            elif pede and quando >= corte:
                fila.append((m["id"], c))
    if ver:
        print(f"{len(fila)} para responder; {'primeira execução marcaria tudo como visto' if primeira else 'modo ver: nada enviado'}.")
        return
    if primeira:
        ESTADO.write_text(json.dumps(estado, ensure_ascii=False, indent=2) + "\n")
        print("Primeira execução: comentários existentes marcados como vistos, nada enviado.")
        return
    for midia, c in fila[:MAX_POR_RODADA]:
        slug = midias.get(str(midia), "")
        try:
            chamar("POST", f"{ig}/messages", recipient=json.dumps({"comment_id": c["id"]}),
                   message=json.dumps({"text": mensagem(base, slug, "")}))
            estado[c["id"]] = {"status": "dm", "data": time.strftime("%Y-%m-%d %H:%M")}
            try:
                chamar("POST", f"{c['id']}/replies", message=random.choice(PUBLICAS))
            except ErroInstagram as e:
                print(f"  (DM enviada; resposta pública falhou: {e})")
            print(f"  respondido {c['id']} ({slug or 'links'})")
        except ErroInstagram as e:
            tent = estado.get(c["id"], {}).get("tentativas", 0) + 1
            estado[c["id"]] = {"status": "falhou" if tent >= 3 else "tentar", "tentativas": tent,
                               "erro": str(e)[:200], "data": time.strftime("%Y-%m-%d %H:%M")}
            print(f"  FALHOU {c['id']}: {e}")
        time.sleep(4)
    ESTADO.write_text(json.dumps(estado, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    try:
        main(ver=sys.argv[1:] == ["ver"])
    except BaseException as e:  # o erro vai para o log (content/analise/comentarios.log)
        print(f"ERRO: {e}")
        sys.exit(1)
