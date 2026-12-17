"""Coletor para sites feitos na plataforma Tecimob.

Descoberta: /sitemap.xml lista todas as URLs /imovel/<slug>/<referencia>.
Detalhe: cada página já traz os dados no HTML (confirmado em dez/2026).
"""
import re

from bs4 import BeautifulSoup

from ..util import fetch, parse_brl, parse_number_br, price_in_text

URL_RE = re.compile(r"/imovel/([^/]+)/(\d+)/?$")
IMG_RE = re.compile(
    r"https://imagens\.tecimob\.com\.br/media/[0-9a-fA-F\-]+/properties/[0-9a-fA-F\-]+/images/"
    r"(\d+)x(\d+)/[a-zA-Z_\-]+/([^\"'\s\)\\<>]+)"
)
STOPS = {
    "descricao": ["Cômodos", "Áreas", "Características", "Valores", "Outras Informações"],
    "caracteristicas": ["Valores", "Outras Informações", "Proximidades", "Localização", "Áreas", "Cômodos"],
}
TIPOS = [
    ("apartamento", "apartamento"), ("casa", "casa"), ("terreno", "terreno"),
    ("chacara", "chácara"), ("predio", "prédio"), ("sobrado", "casa"),
    ("area", "área"), ("sala", "comercial"), ("galpao", "galpão"), ("comercial", "comercial"),
]


def discover(cfg, session, delay):
    """Devolve lista de URLs de imóveis a partir do sitemap."""
    base = cfg["base_url"].rstrip("/")
    r = fetch(session, base + "/sitemap.xml", delay)
    if r is None:
        return []
    urls = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", r.text)
    out, seen = [], set()
    for u in urls:
        if URL_RE.search(u) and u not in seen:  # ignora /imovel/<slug> sem referência
            seen.add(u)
            out.append(u)
    return out


def _lines(soup):
    for t in soup(["script", "style", "noscript"]):
        t.decompose()
    return [l.strip() for l in soup.get_text("\n", strip=True).split("\n") if l.strip()]


def _section(lines, heading, stops):
    try:
        i = next(k for k, l in enumerate(lines) if l.lower() == heading.lower())
    except StopIteration:
        return []
    out = []
    stops_l = {s.lower() for s in stops}
    for l in lines[i + 1:]:
        if l.lower() in stops_l:
            break
        out.append(l)
    return out


def _photos(raw_html, og_image):
    raw = raw_html.replace("\\/", "/")
    best = {}  # nome do arquivo -> (area, url), mantém a ordem da primeira aparição
    order = []
    cand = list(IMG_RE.finditer(raw))
    if og_image:
        cand = [m for m in [IMG_RE.search(og_image)] if m] + cand
    for m in cand:
        w, h, name = int(m.group(1)), int(m.group(2)), m.group(3)
        url = m.group(0)
        if name not in best:
            order.append(name)
            best[name] = (w * h, url)
        elif w * h > best[name][0]:
            best[name] = (w * h, url)
    return [best[n][1] for n in order][:40]


def parse(html, url, cfg):
    soup_meta = BeautifulSoup(html, "html.parser")

    def meta(prop):
        t = soup_meta.find("meta", attrs={"property": prop}) or soup_meta.find("meta", attrs={"name": prop})
        return t.get("content", "").strip() if t else ""

    og_title, og_image = meta("og:title"), meta("og:image")
    m = URL_RE.search(url)
    slug = m.group(1) if m else ""
    lines = _lines(soup_meta)
    flat = " ".join(lines)

    h1 = soup_meta.find("h1")
    titulo_origem = h1.get_text(" ", strip=True) if h1 else ""

    # descrição e características (por seção, independe do aninhamento do HTML)
    desc_lines = _section(lines, "Descrição do imóvel", STOPS["descricao"])
    desc_lines = [l for l in desc_lines if not l.lower().startswith("as informações estão sujeitas")]
    descricao = "\n".join(desc_lines).strip()
    carac = _section(lines, "Características", STOPS["caracteristicas"])

    preco = parse_brl(flat)  # o primeiro R$ da página é o do cabeçalho
    preco_texto = price_in_text(descricao, preco)

    def num(pattern, text=flat):
        mm = re.search(pattern, text, re.I)
        return int(mm.group(1)) if mm else None

    comodos = " ".join(_section(lines, "Cômodos", ["Áreas", "Características", "Valores", "Outras Informações"])) or flat
    quartos = num(r"(\d+)\s*Dormit[óo]rios?")
    suites = num(r"(\d+)\s*Su[ií]tes?", comodos)
    banheiros = num(r"(\d+)\s*Banheiros?", comodos)
    vagas = num(r"(\d+)\s*(?:Garagens|Garagem|Vagas?)\b")

    areas = {}
    for lab, val in re.findall(
            r"((?:Terreno )?Área (?:Construída|Útil|Privativa|Total|do Terreno|Comum|Externa))\s*:\s*([\d\.,]+)\s*m", flat):
        areas[lab.strip()] = parse_number_br(val)
    area_c = areas.get("Área Construída") or areas.get("Área Útil") or areas.get("Área Privativa")
    area_t = areas.get("Terreno Área Total") or areas.get("Área Total") or areas.get("Terreno Área Útil")
    if area_c is None:  # cabeçalho: "202 m² (Construída)"
        mm = re.search(r"([\d\.,]+)\s*m\s*²?\s*\(\s*Constru", flat)
        area_c = parse_number_br(mm.group(1)) if mm else None

    def sim_nao(label):
        mm = re.search(label + r":\s*(Sim|Não|Nao)", flat, re.I)
        return None if not mm else int(mm.group(1).lower() == "sim")

    ref_m = re.search(r"Refer[êe]ncia:\s*([A-Za-z0-9\-]+)", flat)
    ref = (ref_m.group(1) if ref_m else (m.group(2) if m else None))

    # endereço: "Rua X - Bairro - Cidade/UF - CEP"
    rua = bairro = cidade = uf = cep = None
    loc = re.search(r"Localização\s+(.+?)\s+Conheça a cidade", flat)
    parts = [p.strip() for p in loc.group(1).split(" - ")] if loc else []
    rest = []
    for p in parts:
        mc = re.match(r"^(.+)/([A-Z]{2})$", p)
        if mc:
            cidade, uf = mc.group(1), mc.group(2)
        elif re.match(r"^\d{5}-?\d{3}$", p):
            cep = p
        else:
            rest.append(p)
    if len(rest) >= 2:
        rua, bairro = rest[0], rest[1]
    elif len(rest) == 1:
        bairro = rest[0]
    if not bairro:  # linha do cabeçalho "Bairro - Cidade/UF"
        mh = re.search(r"([^\n]+?) - ([A-Za-zÀ-ú ]+)/([A-Z]{2})", flat[:600])
        if mh:
            bairro, cidade, uf = mh.group(1).split(" Residencial ")[-1].strip(), mh.group(2).strip(), mh.group(3)
    if not bairro:
        mb = re.search(r"no-bairro-(.+?)-em-", slug)
        bairro = mb.group(1).replace("-", " ").title() if mb else None

    tipo = "outro"
    for key, label in TIPOS:
        if slug.startswith(key) or key in slug.split("-")[:2]:
            tipo = label
            break
    negocio = "aluguel" if re.search(r"alug|locacao", slug) else "venda"

    sit = re.search(r"\)\s*([A-Za-zÀ-ú ]+?)\s*\(Situação\)", flat)

    return {
        "ref": ref,
        "url": url,
        "tipo": tipo,
        "negocio": negocio,
        "titulo": og_title or titulo_origem,
        "bairro": bairro,
        "cidade": cidade or "Araras",
        "uf": uf or "SP",
        "endereco": rua,
        "cep": cep,
        "preco": preco,
        "preco_texto": preco_texto,
        "quartos": quartos,
        "suites": suites,
        "banheiros": banheiros,
        "vagas": vagas,
        "area_construida": area_c,
        "area_total": area_t,
        "descricao": descricao,
        "caracteristicas": carac,
        "fotos": _photos(html, og_image),
        "financiamento": sim_nao("Aceita Financiamento"),
        "mcmv": sim_nao("Minha Casa Minha Vida"),
        "extra": {"titulo_origem": titulo_origem, "situacao": sit.group(1).strip() if sit else None, "areas": areas},
    }
