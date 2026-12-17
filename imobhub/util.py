"""Funções auxiliares: números em formato brasileiro, slug, HTTP."""
import re
import time
import unicodedata

import requests


def parse_number_br(s):
    """'1.234,56' -> 1234.56 | '202' -> 202.0 | None se não achar."""
    if s is None:
        return None
    s = str(s).strip()
    if not s:
        return None
    s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def parse_brl(text):
    """Primeiro valor 'R$ 426.000,00' do texto -> 426000.0."""
    if not text:
        return None
    m = re.search(r"R\$\s*([\d\.]+(?:,\d{1,2})?)", text)
    return parse_number_br(m.group(1)) if m else None


def all_brl(text):
    """Todos os valores 'R$ ...' do texto. 'R$ 299 mil' vira 299000."""
    out = []
    for num, mil in re.findall(r"R\$\s*([\d\.]+(?:,\d{1,2})?)(\s*mil\b)?", text or "", re.I):
        v = parse_number_br(num)
        if v is not None:
            out.append(v * 1000 if mil else v)
    return out


def price_in_text(text, preco):
    """Preço citado na descrição para comparar com o preço oficial. Ignora condomínio, IPTU, parcelas etc.:
    só vale valor entre metade e o dobro do preço oficial."""
    if not preco:
        return None
    for v in all_brl(text):
        if 0.5 * preco <= v <= 2 * preco:
            return v
    return None


def slugify(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-zA-Z0-9]+", "-", s).strip("-").lower()
    return s or "imovel"


def fmt_brl(v):
    if v is None:
        return "Consulte"
    return "R$ " + f"{v:,.0f}".replace(",", ".")


def make_session(user_agent):
    s = requests.Session()
    s.headers["User-Agent"] = user_agent
    s.headers["Accept-Language"] = "pt-BR,pt;q=0.9"
    return s


def fetch(session, url, delay=1.0, retries=3, timeout=30, **kw):
    """GET com tentativas. Devolve Response (200) ou None. Nunca levanta exceção."""
    for i in range(retries):
        try:
            r = session.get(url, timeout=timeout, **kw)
            if r.status_code == 200:
                time.sleep(delay)
                return r
            if r.status_code in (404, 410):
                return None
        except requests.RequestException:
            pass
        time.sleep(2 * (i + 1))
    return None
