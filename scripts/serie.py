"""Reel diário com gancho, feito para quem ainda não segue a conta (beleza e moda feminina).

Três formatos, cada um buscando um sinal diferente do Instagram:
  preco    "3 achados de beleza por até R$ X"   -> salvar
  duelo    "Qual você levaria: 1 ou 2?"          -> comentar
  notas    "3 de beleza com nota 4.8 ou mais"    -> assistir até o fim
O preço aparece só no segundo tempo de cada produto, para segurar a pessoa no vídeo.

O build.py chama gerar(), que grava public/reels/serie-<hash>.mp4 e public/reels/serie.json.
O scripts/instagram.py lê o serie.json do site e publica (1 Reel por dia, o mesmo limite de sempre).
Teste local:  python scripts/serie.py <formato> <pasta de saída>
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from PIL import Image, ImageDraw  # noqa: E402
from scripts.instagram import (  # noqa: E402
    APAGADO, AVISO_AFILIADO, AVISO_PRECO, SELO, preco_visto, FUNDO, LARANJA, MARCA, PAPEL, RAIZ, REGISTRO, TINTA, brl, carregar_foto, endereco_curto, fonte, parecido, quebrar)

FORMATOS = ["preco", "duelo", "notas"]
DESEMPENHO = RAIZ / "content" / "analise" / "formatos.json"   # gravado pela análise semanal
NOMES = {"beleza": "beleza", "moda": "moda"}
HASHTAGS = {"beleza": "#achadinhos #beleza #skincare #cabelo #achadinhosdebeleza",
            "moda": "#achadinhos #modafeminina #acessorios #look #achadinhosdemoda"}
L, A = 1080, 1920   # o Instagram cobre o topo (~200 px) e a base (~400 px) com botões e legenda


def hoje_br() -> dt.date:
    return (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=3)).date()


def nota(p: dict) -> float:
    m = re.search(r"Nota (\d(?:[.,]\d)?)", " ".join(str(x) for x in p.get("pros") or []))
    return float(m.group(1).replace(",", ".")) if m else 0.0


def formato_do_dia(dia: dt.date) -> str:
    """Reveza os três. Quando cada um tiver 3 medições ou mais, o melhor sai em metade dos dias."""
    try:
        medidos = json.loads(DESEMPENHO.read_text(encoding="utf-8"))
    except Exception:
        medidos = {}
    if all(medidos.get(f, {}).get("posts", 0) >= 3 for f in FORMATOS):
        melhor = max(FORMATOS, key=lambda f: medidos[f]["alcance_medio"])
        outros = [f for f in FORMATOS if f != melhor]
        return [melhor, outros[0], melhor, outros[1]][dia.toordinal() % 4]
    return FORMATOS[dia.toordinal() % 3]


def escolher(produtos: list[dict], registro: dict, dia: dt.date, formato: str) -> tuple[str, list[dict]] | None:
    quantos = 2 if formato == "duelo" else 3
    corte = (dia - dt.timedelta(days=14)).isoformat()
    recentes = {s for v in registro.values() if v["data"][:10] >= corte for s in v.get("slugs", [])}
    # beleza na maior parte dos dias, moda em um de cada três ciclos
    ordem = ["moda", "beleza"] if (dia.toordinal() // 3) % 3 == 2 else ["beleza", "moda"]
    for repetir in (False, True):   # só repete produto recente se não houver outro jeito
        for cat in ordem:
            fila = [p for p in produtos if p.get("categoria") == cat and not p["sem_preco"] and p.get("preco")
                    and p.get("instagram", True) is not False and (dia - p["visto"]).days <= 7
                    and (repetir or p["slug"] not in recentes)]
            if formato == "notas":
                fila = [p for p in fila if nota(p) >= 4.5]
                fila.sort(key=lambda p: (-nota(p), -(p.get("pontos") or 0), p["slug"]))
            elif formato == "preco":
                fila.sort(key=lambda p: (float(p["preco"]), p["slug"]))
                fila = sorted(fila[:8], key=lambda p: (-(p.get("pontos") or 0), p["slug"]))
            else:
                fila.sort(key=lambda p: (-(p.get("pontos") or 0), p["slug"]))
            itens: list[dict] = []
            for p in fila:
                if any(parecido(p["titulo"], x["titulo"]) for x in itens):
                    continue
                foto = carregar_foto(p.get("imagem"))
                if foto is None:
                    continue
                itens.append({**p, "_foto": foto})
                if len(itens) == quantos:
                    return cat, itens
    return None


def teto(itens: list[dict]) -> int:
    return int(math.ceil(max(float(p["preco"]) for p in itens) / 10) * 10)


# ---------------------------------------------------------------- telas

def _tela(escura: bool = False) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (L, A), TINTA if escura else FUNDO)
    return img, ImageDraw.Draw(img)


def _centro(d, y: int, texto: str, f, cor, linhas: int = 4, passo: float = 1.18) -> int:
    for linha in quebrar(texto, f, L - 160, linhas):
        d.text((L // 2, y), linha, font=f, fill=cor, anchor="ma")
        y += int(f.size * passo)
    return y


def _foto(img, d, foto: Image.Image, caixa: tuple[int, int, int, int]) -> None:
    d.rounded_rectangle(caixa, radius=44, fill=PAPEL)
    f = foto.copy()
    lw, lh = caixa[2] - caixa[0] - 60, caixa[3] - caixa[1] - 60
    escala = min(lw / f.width, lh / f.height)
    f = f.resize((max(1, int(f.width * escala)), max(1, int(f.height * escala))), Image.LANCZOS)
    img.paste(f, ((caixa[0] + caixa[2] - f.width) // 2, (caixa[1] + caixa[3] - f.height) // 2))


def _faixa(d, y: int, texto: str, f, fundo, cor) -> None:
    w = f.getlength(texto) + 90
    d.rounded_rectangle([(L - w) / 2, y, (L + w) / 2, y + f.size * 1.6], radius=30, fill=fundo)
    d.text((L / 2, y + f.size * 0.8), texto, font=f, fill=cor, anchor="mm")


def _aviso(d, y: int, texto: str, cor=APAGADO) -> None:
    d.text((L // 2, y), texto, font=fonte(600, 34), fill=cor, anchor="mm")


def tela_gancho(gancho: str, apoio: str, itens: list[dict]) -> Image.Image:
    img, d = _tela(escura=True)
    y = _centro(d, 290, gancho, fonte(800, 104), PAPEL)
    _centro(d, y + 20, apoio, fonte(600, 50), LARANJA, 2)
    _aviso(d, 945, SELO, (201, 205, 214))
    n = len(itens)
    lado = (L - 120 - 30 * (n - 1)) // n
    topo = 1000
    for i, p in enumerate(itens):
        x = 60 + i * (lado + 30)
        _foto(img, d, p["_foto"], (x, topo, x + lado, topo + min(lado, 460)))
    return img


def tela_produto(p: dict, selo: str, mostra_preco: bool) -> Image.Image:
    img, d = _tela()
    _faixa(d, 235, selo, fonte(800, 56), TINTA, PAPEL)
    _foto(img, d, p["_foto"], (90, 350, L - 90, 1070))
    _centro(d, 1100, p["titulo"], fonte(600, 50), TINTA, 2)
    if mostra_preco:
        _faixa(d, 1245, brl(p["preco"]), fonte(800, 110), LARANJA, PAPEL)
        n = nota(p)
        if n:
            d.text((L // 2, 1465), f"Nota {n:.1f} no anúncio".replace(".", ","), font=fonte(600, 40), fill=APAGADO, anchor="mm")
        _aviso(d, 1520, preco_visto(p))
    else:
        _faixa(d, 1245, "Quanto custa?", fonte(800, 76), PAPEL, TINTA)
    return img


def tela_duelo(itens: list[dict]) -> Image.Image:
    img, d = _tela()
    _centro(d, 240, "1 ou 2?", fonte(800, 130), TINTA, 1)
    for i, p in enumerate(itens):
        x = 50 + i * 500
        _foto(img, d, p["_foto"], (x, 450, x + 480, 1000))
        d.ellipse([x + 20, 470, x + 130, 580], fill=LARANJA)
        d.text((x + 75, 525), str(i + 1), font=fonte(800, 66), fill=PAPEL, anchor="mm")
        d.text((x + 240, 1065), brl(p["preco"]), font=fonte(800, 64), fill=TINTA, anchor="mm")
    _aviso(d, 1135, preco_visto(min(itens, key=lambda p: p["visto"])))
    _centro(d, 1190, "Comenta o número do seu preferido", fonte(800, 64), LARANJA, 2)
    return img


def tela_final(chamada: str, site: dict) -> Image.Image:
    img, d = _tela(escura=True)
    y = _centro(d, 480, chamada, fonte(800, 92), PAPEL)
    y = _centro(d, y + 50, "Comenta QUERO que o link chega no seu direct", fonte(600, 54), LARANJA, 3)
    logo = Image.open(MARCA / "icone-512.png").convert("RGBA")
    logo.thumbnail((190, 190), Image.LANCZOS)
    img.paste(logo, ((L - logo.width) // 2, y + 60), logo)
    d.text((L // 2, y + 300), "@" + endereco_curto(site), font=fonte(600, 44), fill=PAPEL, anchor="mm")
    _aviso(d, y + 380, SELO, (201, 205, 214))
    _aviso(d, y + 426, "Preços podem mudar a qualquer momento", (201, 205, 214))
    return img


# ---------------------------------------------------------------- roteiro

def roteiro(formato: str, cat: str, itens: list[dict], site: dict) -> tuple[str, list[tuple[Image.Image, float]]]:
    """Devolve o gancho e as cenas (imagem, segundos)."""
    nome = NOMES[cat]
    if formato == "duelo":
        gancho, apoio = f"Até {brl(teto(itens))[:-3]}: qual você levaria?", "Escolhe antes de ver o preço"
        fim = "Manda pra amiga que ia escolher o outro"
    elif formato == "notas":
        gancho = f"{len(itens)} achados de {nome} com nota {min(nota(p) for p in itens):.1f} ou mais".replace(".", ",")
        apoio, fim = "O último é o mais bem avaliado", "Salva pra lembrar na hora de comprar"
        itens.sort(key=nota)
        if len({nota(p) for p in itens[-2:]}) == 1:   # empate no topo: não promete o que não é verdade
            apoio = "Olha o preço de cada um"
    else:
        gancho = f"{len(itens)} achados de {nome} por até {brl(teto(itens))[:-3]}"
        itens.sort(key=lambda p: -float(p["preco"]))
        apoio, fim = "O último é o mais barato", "Salva pra comprar depois"
    cenas = [(tela_gancho(gancho, apoio, itens), 2.0)]
    for i, p in enumerate(itens):
        selo = f"Opção {i + 1}" if formato == "duelo" else f"{i + 1} de {len(itens)}"
        cenas += [(tela_produto(p, selo, False), 1.1), (tela_produto(p, selo, True), 1.9)]
    if formato == "duelo":
        cenas.append((tela_duelo(itens), 2.6))
    cenas.append((tela_final(fim, site), 2.2))
    return gancho, cenas


def legenda(formato: str, cat: str, gancho: str, itens: list[dict], dia: dt.date) -> str:
    acao = {"preco": "💾 Salva pra comprar depois", "duelo": "💬 Comenta 1 ou 2: qual você levaria?",
            "notas": "💾 Salva pra lembrar na hora de comprar"}[formato]
    linhas = [gancho, f"📢 {SELO}", ""]
    linhas += [f"{i}. {p['titulo']}: {brl(p['preco'])}" for i, p in enumerate(itens, 1)]
    linhas += ["", acao, "📲 Comenta QUERO que eu te mando os links no direct", "🔗 Ou no link da bio", "",
               f"⚠️ Preços vistos no Mercado Livre em {dia:%d/%m}. {AVISO_PRECO}", f"{SELO}. {AVISO_AFILIADO}", "", HASHTAGS[cat]]
    return "\n".join(linhas)


def montar_video(cenas: list[tuple[Image.Image, float]], destino: Path) -> bool:
    if not shutil.which("ffmpeg"):
        return False
    destino.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as pasta:
        cmd, filtros = ["ffmpeg", "-y", "-loglevel", "error"], []
        for i, (img, seg) in enumerate(cenas):
            arq = Path(pasta) / f"{i}.png"
            img.save(arq)
            cmd += ["-i", str(arq)]
            q = round(seg * 30)
            filtros.append(f"[{i}:v]scale=2160:3840,zoompan=z='1+0.035*on/{q}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
                           f":d={q}:s={L}x{A}:fps=30,scale=out_range=tv,format=yuv420p,setsar=1[v{i}]")
        total = sum(round(s * 30) for _, s in cenas) / 30
        filtros.append("".join(f"[v{i}]" for i in range(len(cenas))) + f"concat=n={len(cenas)}:v=1:a=0[v]")
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-filter_complex", ";".join(filtros),
                "-map", "[v]", "-map", f"{len(cenas)}:a", "-t", f"{total:.3f}",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", "-color_range", "tv",
                "-c:a", "aac", "-b:a", "64k", "-map_metadata", "-1", "-movflags", "+faststart", str(destino)]
        return subprocess.run(cmd).returncode == 0


def gerar(produtos: list[dict], site: dict, saida: Path, formato: str | None = None) -> dict | None:
    dia = hoje_br()
    registro = json.loads(REGISTRO.read_text(encoding="utf-8")) if REGISTRO.exists() else {}
    formato = formato or formato_do_dia(dia)
    escolha = escolher(produtos, registro, dia, formato)
    if not escolha:
        print("Série: não há produtos com preço recente para o Reel de hoje.")
        return None
    cat, itens = escolha
    gancho, cenas = roteiro(formato, cat, itens, site)
    texto = legenda(formato, cat, gancho, itens, min(p["visto"] for p in itens))
    # o nome muda quando o conteúdo muda: vídeo e legenda nunca se desencontram no cache
    marca = hashlib.sha1((dia.isoformat() + texto).encode()).hexdigest()[:10]
    if not montar_video(cenas, saida / f"serie-{marca}.mp4"):
        print("Série: não consegui gerar o vídeo.")
        return None
    info = {"id": f"serie-{dia.isoformat()}-{formato}", "dia": dia.isoformat(), "formato": formato, "categoria": cat,
            "video": f"reels/serie-{marca}.mp4", "legenda": texto, "slugs": [p["slug"] for p in itens]}
    (saida / "serie.json").write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Série: {gancho}")
    return info


if __name__ == "__main__":
    import build
    _site, _produtos = build.carregar()
    print(json.dumps(gerar(_produtos, _site, Path(sys.argv[2]), sys.argv[1]), ensure_ascii=False, indent=2))
