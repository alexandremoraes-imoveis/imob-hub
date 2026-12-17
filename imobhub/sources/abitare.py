"""Coletor para sites WordPress com tema imobiliário (post type `estate_property`), como a Abitare.

Conferido contra a página real em dez/2026 (ficha "Detalhes da Acomodação", "Visão geral", galeria).
Se o site mudar de tema, rode `python run.py --check <url> --tipo abitare` e confira os campos.
"""
import re

from bs4 import BeautifulSoup

from ..util import fetch, parse_brl, parse_number_br, price_in_text, slugify

LOC_RE = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>")
PROP_LINK_RE = re.compile(r"https?://[^\"'\s<>]+/estate_property/[^\"'\s<>/]+/?")
UPLOAD_RE = re.compile(r"https?://[^\"'\s\)\\<>]+/wp-content/uploads/\d{4}/\d{2}/[^\"'\s\)\\<>]+\.(?:jpe?g|png|webp)", re.I)
SKIP_IMG = ("logo", "favicon", "cropped-", "icon", "avatar", "placeholder", "andre", "giving-keys")
DESC_SELECTORS = [
    "#wpestate_property_description_section", ".wpestate_property_description",
    "#description", ".property-description", "div.property_description", "[id*=description]",
]
CARAC_HEADINGS = ("Facilidades e Características", "Características", "Comodidades")
CARAC_STOPS = {"mapa", "anúncios semelhantes", "anuncios semelhantes", "sobre nós", "entre em contato",
               "últimos imóveis", "ultimos imóveis", "contate-nos", "comparar listagens"}
GRUPOS = {"utilidades", "outras funcionalidades", "exterior", "interior", "comodidades"}
TIPOS = ("apartamento", "casa", "sobrado", "terreno", "comercial", "chacara", "area")


def discover(cfg, session, delay):
    base = cfg["base_url"].rstrip("/")
    found = []

    def add(u):
        u = u.rstrip("/") + "/"
        if u not in found:
            found.append(u)

    # 1) API REST do WordPress
    page = 1
    while page < 30:
        r = fetch(session, base + "/wp-json/wp/v2/estate_property", delay, retries=2,
                  params={"per_page": 100, "page": page, "_fields": "id,link,status"})
        if r is None:
            break
        try:
            data = r.json()
        except ValueError:
            break
        if not isinstance(data, list) or not data:
            break
        for d in data:
            if d.get("link"):
                add(d["link"])
        if page >= int(r.headers.get("X-WP-TotalPages", 1)):
            break
        page += 1
    if found:
        return found

    # 2) sitemaps
    queue = [base + p for p in ("/wp-sitemap-posts-estate_property-1.xml", "/sitemap_index.xml",
                                "/sitemap.xml", "/property-sitemap.xml")]
    visited = set()
    while queue:
        sm = queue.pop(0)
        if sm in visited:
            continue
        visited.add(sm)
        r = fetch(session, sm, delay, retries=1)
        if r is None:
            continue
        for loc in LOC_RE.findall(r.text):
            if "/estate_property/" in loc:
                add(loc)
            elif loc.endswith(".xml") and ("propert" in loc or "estate" in loc):
                queue.append(loc)
    if found:
        return found

    # 3) listagem de imóveis do site
    for path in ("/properties-standard-list/", "/"):
        r = fetch(session, base + path, delay, retries=1)
        if r:
            for u in PROP_LINK_RE.findall(r.text):
                add(u)
    return found


def _first_int(patterns, text):
    for p in patterns:
        m = re.search(p, text, re.I)
        if m:
            return int(m.group(1))
    return None


def _section(lines, headings, stops, maxn=30):
    norm = lambda s: s.lower().strip("*:• ")
    hs = {h.lower() for h in headings}
    try:
        i = next(k for k, l in enumerate(lines) if norm(l) in hs)
    except StopIteration:
        return []
    out = []
    for l in lines[i + 1:]:
        if norm(l) in stops:
            break
        if norm(l) in GRUPOS or norm(l).startswith("detalhes "):  # subtítulos de grupo, não são comodidades
            continue
        if len(l) <= 60:
            out.append(l)
        if len(out) >= maxn:
            break
    return out


def _stem(u):
    name = u.rsplit("/", 1)[-1]
    return re.sub(r"(-scaled)?(-\d+)?\.\w+$", "", name)


def _folder(u):
    m = re.search(r"/uploads/(\d{4}/\d{2})/", u)
    return m.group(1) if m else None


def _family(u):
    m = re.match(r"([A-Za-z_]+?)[-_]?(\d{3,})", u.rsplit("/", 1)[-1])
    return (m.group(1).lower(), int(m.group(2))) if m else None


def _filter_gallery(fotos, max_gap=500):
    """Mantém só as fotos do próprio imóvel: mesma pasta de upload e mesma série de numeração da foto principal.
    (As páginas trazem também fotos do corretor, de outros anúncios e imagens do tema.)"""
    if not fotos:
        return fotos
    main = fotos[0]
    fam, folder = _family(main), _folder(main)
    out = []
    for u in fotos:
        if _folder(u) != folder:
            continue
        f = _family(u)
        if fam and (not f or f[0] != fam[0] or abs(f[1] - fam[1]) > max_gap):
            continue
        out.append(u)
    return out or fotos[:1]


def parse(html, url, cfg):
    soup = BeautifulSoup(html, "html.parser")
    own = url.rstrip("/").split("/")[-1]
    # cards de OUTROS imóveis (rodapé "Últimos imóveis", "semelhantes") não podem vazar fotos/preços para este
    for a in soup.find_all("a", href=re.compile(r"/estate_property/")):
        if own not in a.get("href", ""):
            a.decompose()

    def meta(prop):
        t = soup.find("meta", attrs={"property": prop}) or soup.find("meta", attrs={"name": prop})
        return t.get("content", "").strip() if t else ""

    og_image, og_desc = meta("og:image"), meta("og:description")
    h1 = soup.find("h1")
    titulo = h1.get_text(" ", strip=True) if h1 else re.split(r"\s[-|–]\s", meta("og:title") or "")[0]

    def link_texts(fragment):
        return [a.get_text(" ", strip=True) for a in soup.find_all("a", href=re.compile(fragment))
                if a.get_text(strip=True)]

    cats = link_texts(r"/property_category/")
    acts = link_texts(r"/property_action_category/")
    areas_ = [a for a in link_texts(r"/property_area/") if a.lower() not in ("all", "todos")]
    cidades = link_texts(r"/property_city/")

    # descrição
    descricao = ""
    for sel in DESC_SELECTORS:
        el = soup.select_one(sel)
        if el and len(el.get_text(strip=True)) > 40:
            descricao = el.get_text("\n", strip=True)
            break
    if not descricao:
        descricao = og_desc
    dl = descricao.split("\n")
    if dl and re.fullmatch(r"\W*Descri[çc][ãa]o\W*", dl[0].strip()):  # tira o título "*Descrição"
        descricao = "\n".join(dl[1:]).strip()

    raw = str(soup).replace("\\/", "/")
    for t in soup(["script", "style", "noscript"]):
        t.decompose()
    lines = [l.strip() for l in soup.get_text("\n", strip=True).split("\n") if l.strip()]
    flat = " ".join(lines)
    body_text = flat + "\n" + descricao

    # referência: "ID da propriedade: 31266" (é o id do post no WordPress)
    ref = None
    m = re.search(r"ID d[ao] (?:propriedade|im[óo]vel)\s*:?\s*(\d+)", flat, re.I)
    if m:
        ref = m.group(1)
    for p in (r"rel=['\"]shortlink['\"][^>]*href=['\"][^'\"]*\?p=(\d+)", r"\bpostid-(\d+)\b"):
        if ref:
            break
        m = re.search(p, raw)
        if m:
            ref = m.group(1)
    if not ref:
        ref = own

    preco = parse_brl(flat)

    # A ficha usa "Rótulo: valor". A "Visão geral" usa "0 Quartos 3 Banheiros 105 m2" (e mostra 0 quartos
    # mesmo com 3 dormitórios) e a ficha grafa "Quartas": por isso a forma com ":" vem primeiro.
    quartos = (_first_int([r"Quart[oa]s\s*:\s*(\d+)"], flat)
               or _first_int([r"(\d+)\s*(?:dormit[óo]rios?|quartos?)"], descricao)
               or _first_int([r"(\d+)\s*Quart[oa]s"], flat))
    suites = _first_int([r"(\d+)\s*su[ií]tes?"], descricao) or _first_int([r"(\d+)\s*su[ií]tes?"], flat)
    banheiros = _first_int([r"Banheiros\s*:\s*(\d+)", r"(\d+)\s*banheiros?"], flat) \
        or _first_int([r"(\d+)\s*banheiros?"], descricao)
    vagas = _first_int([r"Gara(?:gem|gens)\s*:\s*(\d+)", r"Vagas\s*:\s*(\d+)",
                        r"(\d+)\s*(?:vagas?|gara(?:gem|gens))\b"], body_text)

    def area(patterns):
        for p in patterns:
            m = re.search(p, body_text, re.I)
            if m:
                return parse_number_br(m.group(1))
        return None

    area_c = area([r"[ÁA]rea\s+constru[íi]da\s*:?\s*([\d\.,]+)", r"([\d\.,]+)\s*m²\s*de\s*(?:cons|área\s*constr)",
                   r"constru[íi]d[ao]s?\s*:?\s*([\d\.,]+)\s*m", r"([\d\.,]+)\s*m²\s*constru",
                   r"Tamanho da propriedade\s*:\s*([\d\.,]+)"])
    area_t = area([r"[ÁA]rea\s+(?:do\s+)?terreno\s*:?\s*([\d\.,]+)", r"([\d\.,]+)\s*m²\s*de\s*terreno",
                   r"Tamanho do lote da propriedade\s*:\s*([\d\.,]+)", r"terreno\s*:?\s*([\d\.,]+)\s*m"])

    me = re.search(r"Endere[çc]o\s*:\s*(.+?)\s+(?:Cidade|Bairro|Estado|Pa[íi]s|CEP|Zip)\b", flat)
    endereco = me.group(1).strip() if me else None
    mcep = re.search(r"(?:CEP|Zip)\s*:?\s*(\d{5}-?\d{3})", flat, re.I)  # só com rótulo (cards de outros imóveis têm CEP)

    # fotos: og:image primeiro, depois as do HTML; filtra o que não é deste imóvel
    by_key, order = {}, []
    for u in ([og_image] if og_image else []) + UPLOAD_RE.findall(raw):
        u = u[u.rfind("http"):]  # "pinterest.com/...?media=https://site/.../IMG.jpg" -> só a imagem
        full = re.sub(r"-\d{2,4}x\d{2,4}(?=\.\w+$)", "", u)
        key = re.sub(r"-scaled(?=\.\w+$)", "", full)  # IMG_1-scaled.jpg e IMG_1.jpg são a mesma foto
        if "wp-content/uploads" not in full or any(s in full.lower() for s in SKIP_IMG):
            continue
        if key in by_key:
            if "-scaled" in full and "-scaled" not in by_key[key]:
                by_key[key] = full  # prefere a versão "-scaled" (mais leve que o original de câmera)
            continue
        by_key[key] = full
        order.append(key)
    fotos = _filter_gallery([by_key[k] for k in order])[:25]

    # tipo e negócio: o título do anúncio manda (os links de categoria também listam outros anúncios)
    tslug = slugify(f"{titulo} {own}")
    pos = {k: tslug.find(k) for k in TIPOS if tslug.find(k) >= 0}
    tipo = min(pos, key=pos.get) if pos else None
    if tipo == "sobrado":
        tipo = "casa"
    if tipo == "chacara":
        tipo = "chácara"
    if tipo == "area":
        tipo = "área"
    if not tipo and cats:
        tipo = {"casa": "casa", "apartamento": "apartamento", "comercial": "comercial",
                "terreno": "terreno"}.get(cats[0].lower().rstrip("s") if cats[0].lower() != "casas" else "casa")
    if re.search(r"alug|locacao", tslug):
        negocio = "aluguel"
    elif "venda" in tslug:
        negocio = "venda"
    else:
        negocio = "aluguel" if acts and re.search(r"alug|loca", acts[0], re.I) else "venda"

    return {
        "ref": ref,
        "url": url,
        "tipo": tipo or "outro",
        "negocio": negocio,
        "titulo": titulo,
        "bairro": areas_[0] if areas_ else None,
        "cidade": cidades[0] if cidades else "Araras",  # o tema marca "las-vegas" no slug, usamos o texto do link
        "uf": "SP",
        "endereco": endereco,
        "cep": mcep.group(1) if mcep else None,
        "preco": preco,
        "preco_texto": price_in_text(descricao, preco),
        "quartos": quartos,
        "suites": suites,
        "banheiros": banheiros,
        "vagas": vagas,
        "area_construida": area_c,
        "area_total": area_t,
        "descricao": descricao,
        "caracteristicas": _section(lines, CARAC_HEADINGS, CARAC_STOPS),
        "fotos": fotos,
        "financiamento": None,
        "mcmv": None,
        "extra": {"categorias": cats[:1], "acoes": acts[:1]},
    }


def enrich(d, session, cfg, delay):
    """Pega a galeria pela API do WordPress (anexos do imóvel), que é exata. Se a API estiver fechada,
    mantém as fotos filtradas lidas da página."""
    base = cfg["base_url"].rstrip("/")
    try:
        r = fetch(session, base + "/wp-json/wp/v2/media", delay, retries=1,
                  params={"parent": d["ref"], "per_page": 100, "_fields": "id,source_url,menu_order"})
        data = r.json() if r is not None else None
    except Exception:
        return d
    if not isinstance(data, list) or not data:
        return d
    data = [x for x in data if isinstance(x, dict) and x.get("source_url")]
    data.sort(key=lambda x: (x.get("menu_order") or 0, x.get("id") or 0))
    urls = [x["source_url"] for x in data]
    if d["fotos"]:  # a foto de capa vai primeiro
        main = _stem(d["fotos"][0])
        urls.sort(key=lambda u: 0 if _stem(u) == main else 1)
    d["fotos"] = urls[:40]
    return d
