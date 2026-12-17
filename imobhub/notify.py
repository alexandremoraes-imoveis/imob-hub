"""Resumo diário e envio por WhatsApp (CallMeBot, Z-API ou Evolution API)."""
import json
import os
from collections import defaultdict
from urllib.parse import quote

import requests

from .util import fmt_brl

MAX_ITEMS = 12


def build_message(events, sources, today, total_active, site_url=None):
    names = {s["id"]: s["nome"] for s in sources}
    by_src = defaultdict(lambda: defaultdict(list))
    for e in events:
        by_src[e["source"]][e["kind"]].append(e)

    d, m, y = today[8:10], today[5:7], today[0:4]
    out = [f"🏠 *Resumo dos imóveis — {d}/{m}/{y}*"]
    failures = []

    for sid, kinds in by_src.items():
        out.append(f"\n*{names.get(sid, sid)}*")
        for e in kinds.get("falha", []):
            failures.append(f"{names.get(sid, sid)}: {e['detail']}")
        blocks = [
            ("novo", "🆕 Novos", lambda e: f"• {e['detail']} (ref {_ref(e)})"),
            ("preco", "💰 Preço alterado", _fmt_price),
            ("baixado", "🚫 Saíram do ar (tirei do seu site)", lambda e: f"• {e['detail']} (ref {_ref(e)})"),
            ("reativado", "♻️ Voltaram", lambda e: f"• {e['detail']} (ref {_ref(e)})"),
            ("alterado", "✏️ Dados alterados", _fmt_changed),
            ("divergencia", "⚠️ Preço diferente no texto", _fmt_div),
        ]
        any_block = False
        for kind, title, fmt in blocks:
            items = kinds.get(kind, [])
            if not items:
                continue
            any_block = True
            out.append(f"{title} ({len(items)})")
            if kind == "novo" and len(items) > 25:
                out.append("primeira leitura: lista omitida")
                continue
            out += [fmt(e) for e in items[:MAX_ITEMS]]
            if len(items) > MAX_ITEMS:
                out.append(f"… e mais {len(items) - MAX_ITEMS}")
        if not any_block and not kinds.get("falha"):
            out.append("sem mudanças")
        for e in kinds.get("falha", []):
            out.append(f"❗ {e['detail']}")

    out.append(f"\n📊 {total_active} imóveis ativos no seu site")
    if site_url:
        out.append(site_url)
    return "\n".join(out), bool(failures)


def _ref(e):
    return e["listing_id"].split("-", 1)[1] if e.get("listing_id") else "?"


def _j(e):
    try:
        return json.loads(e["detail"])
    except (ValueError, TypeError):
        return {}


def _fmt_price(e):
    j = _j(e)
    return f"• {j.get('titulo', '')}: {fmt_brl(j.get('de'))} → {fmt_brl(j.get('para'))} (ref {_ref(e)})"


def _fmt_changed(e):
    j = _j(e)
    return f"• {j.get('titulo', '')}: mudou {', '.join(j.get('campos', []))} (ref {_ref(e)})"


def _fmt_div(e):
    j = _j(e)
    return (f"• {j.get('titulo', '')}: campo {fmt_brl(j.get('campo'))} × texto {fmt_brl(j.get('descricao'))} "
            f"(ref {_ref(e)}) — usei o do campo")


def has_news(events):
    return any(e["kind"] != "falha" for e in events) or any(e["kind"] == "falha" for e in events)


def send(cfg_notify, text):
    """Envia por WhatsApp. Retorna (ok, mensagem). Segredos vêm de variáveis de ambiente."""
    provider = (cfg_notify.get("provider") or "none").lower()
    to = cfg_notify.get("to", "")
    try:
        if provider == "none":
            return False, "envio desativado (provider=none)"
        if provider == "callmebot":
            r = requests.get("https://api.callmebot.com/whatsapp.php", timeout=30,
                             params={"phone": to, "text": text, "apikey": os.environ["CALLMEBOT_APIKEY"]})
        elif provider == "telegram":
            token = os.environ["TELEGRAM_TOKEN"]
            r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage", timeout=30,
                              data={"chat_id": to, "text": text.replace("*", "")[:4000]})
        elif provider == "zapi":
            url = (f"https://api.z-api.io/instances/{os.environ['ZAPI_INSTANCE']}"
                   f"/token/{os.environ['ZAPI_TOKEN']}/send-text")
            headers = {"Client-Token": os.environ["ZAPI_CLIENT_TOKEN"]} if os.environ.get("ZAPI_CLIENT_TOKEN") else {}
            r = requests.post(url, json={"phone": to, "message": text}, headers=headers, timeout=30)
        elif provider == "evolution":
            url = f"{os.environ['EVOLUTION_URL'].rstrip('/')}/message/sendText/{os.environ['EVOLUTION_INSTANCE']}"
            r = requests.post(url, json={"number": to, "text": text},
                              headers={"apikey": os.environ["EVOLUTION_APIKEY"]}, timeout=30)
        else:
            return False, f"provider desconhecido: {provider}"
        return (r.status_code < 300), f"{provider}: HTTP {r.status_code}"
    except KeyError as e:
        return False, f"faltou a variável de ambiente {e}"
    except requests.RequestException as e:
        return False, f"erro de rede: {e}"
