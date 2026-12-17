#!/usr/bin/env python3
"""Rotina diária: coleta -> compara -> atualiza o site -> avisa no WhatsApp.

  python run.py                 rodada completa
  python run.py --no-notify     não envia WhatsApp (só imprime o resumo)
  python run.py --site-only     só regenera o site com o que já está no banco
  python run.py --check URL --tipo tecimob|abitare   mostra o que o coletor leu de UMA página
  python run.py --test-whatsapp   manda uma mensagem de teste pelo canal de aviso escolhido (WhatsApp/Telegram)
  python run.py --telegram-id     descobre o seu código de conversa do Telegram (precisa de TELEGRAM_TOKEN)
"""
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from imobhub import notify, site, store
from imobhub.sources import REGISTRY
from imobhub.util import fetch, make_session

ROOT = Path(__file__).parent

for _s in (sys.stdout, sys.stderr):  # evita erro de emoji no terminal do Windows
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


# Mesmo bairro, nomes diferentes entre os parceiros (evita duplicar no filtro). Acrescente em config.json:
# "bairros_alias": {"nome como o parceiro escreve (minúsculo)": "Nome padrão"}
DEFAULT_ALIAS = {"belvedere": "Jardim Belvedere", "8 de abril": "Jardim 8 de Abril",
                 "cândida": "Jardim Cândida", "candida": "Jardim Cândida"}


def norm_bairro(b, alias):
    if not b:
        return b
    b = b.strip()
    return alias.get(b.lower(), b)


def load_cfg():
    return json.loads((ROOT / "config.json").read_text(encoding="utf-8"))


def collect(src, session, delay, alias=None):
    """Descobre as URLs da fonte e lê cada página. Devolve (listings, urls, falhas)."""
    mod = REGISTRY[src["tipo"]]
    urls = mod.discover(src, session, delay)
    print(f"[{src['id']}] {len(urls)} imóveis encontrados na listagem")
    listings, failed = [], set()
    for n, u in enumerate(urls, 1):
        r = fetch(session, u, delay)
        if r is None:
            failed.add(u)
            print(f"  ! não consegui abrir {u}")
            continue
        try:
            d = mod.parse(r.text, u, src)
        except Exception as e:  # um imóvel quebrado não pode derrubar a rodada
            failed.add(u)
            print(f"  ! erro lendo {u}: {e}")
            continue
        if not store.valid(d):
            failed.add(u)
            print(f"  ! leitura vazia em {u}")
            continue
        if hasattr(mod, "enrich"):
            d = mod.enrich(d, session, src, delay)
        d["bairro"] = norm_bairro(d.get("bairro"), alias or DEFAULT_ALIAS)
        listings.append(d)
        if n % 20 == 0:
            print(f"  {n}/{len(urls)}")
    return listings, urls, failed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-notify", action="store_true")
    ap.add_argument("--site-only", action="store_true")
    ap.add_argument("--test-whatsapp", action="store_true")
    ap.add_argument("--telegram-id", action="store_true")
    ap.add_argument("--check")
    ap.add_argument("--tipo", default="tecimob")
    a = ap.parse_args()
    cfg = load_cfg()
    session = make_session(cfg["sync"]["user_agent"])
    delay = cfg["sync"]["delay_s"]

    if a.telegram_id:
        import os
        import requests
        tok = os.environ.get("TELEGRAM_TOKEN")
        if not tok:
            sys.exit("Faltou o token. No terminal, digite primeiro:  set TELEGRAM_TOKEN=SEU_TOKEN")
        r = requests.get(f"https://api.telegram.org/bot{tok}/getUpdates", timeout=30)
        if r.status_code != 200:
            sys.exit(f"Telegram recusou (HTTP {r.status_code}). Confira se o token está certo.")
        chats = {}
        for u in r.json().get("result", []):
            c = (u.get("message") or u.get("channel_post") or {}).get("chat")
            if c:
                chats[c["id"]] = c.get("first_name") or c.get("title") or ""
        if not chats:
            sys.exit("Nenhuma conversa encontrada. Abra o seu bot no Telegram, aperte INICIAR (Start), mande um 'oi' e rode de novo.")
        for cid, nome in chats.items():
            print(f"Seu código de conversa: {cid}  ({nome})")
        return

    if a.test_whatsapp:
        ok, msg = notify.send(cfg["notify"], "✅ Teste do Imob Hub: se você recebeu esta mensagem, o aviso diário está funcionando.")
        print("WhatsApp:", "enviado" if ok else "NÃO enviado", "-", msg)
        if not ok and cfg["notify"].get("provider", "none") == "none":
            print('Dica: no config.json troque "provider": "none" por "telegram" (ou "callmebot").')
        return

    if a.check:
        r = fetch(session, a.check, 0)
        if r is None:
            sys.exit("não consegui abrir a página")
        mod = REGISTRY[a.tipo]
        base = "/".join(a.check.split("/")[:3])
        d = mod.parse(r.text, a.check, {})
        if hasattr(mod, "enrich"):
            d = mod.enrich(d, session, {"base_url": base}, 0)
        d["descricao"] = (d["descricao"] or "")[:300] + ("…" if len(d["descricao"] or "") > 300 else "")
        print(json.dumps(d, ensure_ascii=False, indent=2))
        vazios = [k for k in ("ref", "preco", "bairro", "quartos", "area_construida", "fotos") if not d.get(k)]
        print("\nCampos vazios (confira se a página realmente não tem):", vazios or "nenhum")
        return

    (ROOT / "data").mkdir(exist_ok=True)
    db = store.connect(ROOT / "data" / "imob.db")
    now = datetime.now(ZoneInfo("America/Sao_Paulo"))
    today = now.strftime("%Y-%m-%d")
    events = []

    if not a.site_only:
        for src in cfg["sources"]:
            if not src.get("ativo", True):
                continue
            try:
                alias = {**DEFAULT_ALIAS, **{k.lower(): v for k, v in cfg.get("bairros_alias", {}).items()}}
                listings, urls, failed = collect(src, session, delay, alias)
                events += store.sync_source(db, src, listings, urls, failed, today,
                                            cfg["sync"]["min_ratio"], cfg["sync"]["rodadas_para_baixar"])
            except Exception as e:
                events += store._save_events(db, today, [{"source": src["id"], "listing_id": None,
                                                           "kind": "falha", "detail": f"erro inesperado: {e}"}])

    n = site.generate(cfg, db, ROOT / "public")
    print(f"Site gerado com {n} imóveis em public/")

    if not a.site_only:
        total = db.execute("SELECT COUNT(*) FROM listings WHERE ativo=1").fetchone()[0]
        text, has_failure = notify.build_message(events, cfg["sources"], today, total,
                                                 cfg["site"].get("dominio") or None)
        (ROOT / "data" / "ultimo_resumo.txt").write_text(text, encoding="utf-8")
        print("\n" + text + "\n")
        has_changes = any(e["kind"] != "falha" for e in events)
        if not a.no_notify and (has_changes or has_failure or cfg["notify"].get("avisar_sem_mudancas")):
            ok, msg = notify.send(cfg["notify"], text)
            print("WhatsApp:", "enviado" if ok else "NÃO enviado", "-", msg)


if __name__ == "__main__":
    main()
