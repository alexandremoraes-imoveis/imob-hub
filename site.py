"""Gera o site estático (pasta public/) a partir dos imóveis ativos no banco."""
import html
import json
import re
import shutil
from pathlib import Path
from urllib.parse import quote

from . import dedupe
from .util import fmt_brl, slugify

CSS = """
:root{--accent:%(cor)s;--bg:#f6f5f2;--card:#fff;--ink:#1c1f1d;--mute:#69706b;--line:#e4e2dc}
@media (prefers-color-scheme:dark){:root{--bg:#141614;--card:#1d201e;--ink:#eceeea;--mute:#9aa29c;--line:#2c302d}}
*{box-sizing:border-box}body{margin:0;font:16px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:var(--bg);color:var(--ink)}
a{color:inherit;text-decoration:none}.wrap{max-width:1120px;margin:0 auto;padding:0 16px}
header.top{background:var(--card);border-bottom:1px solid var(--line)}header.top .wrap{display:flex;align-items:center;justify-content:space-between;height:64px;gap:12px}
.brand{font-weight:700;font-size:1.15rem;color:var(--accent)}.btn{display:inline-block;background:var(--accent);color:#fff;padding:10px 18px;border-radius:10px;font-weight:600;border:0;cursor:pointer;font-size:1rem}
.btn.wa{background:#1fa855}.btn.ghost{background:transparent;color:var(--accent);border:1px solid var(--accent)}
.hero{padding:28px 0 8px}.hero h1{margin:0 0 4px;font-size:1.7rem}.hero p{margin:0;color:var(--mute)}
.filters{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:14px;margin:16px 0}
.filters label{font-size:.78rem;color:var(--mute);display:block;margin-bottom:2px}
.filters select,.filters input{width:100%%;padding:9px;border:1px solid var(--line);border-radius:8px;background:var(--bg);color:var(--ink);font-size:.95rem}
.count{color:var(--mute);margin:0 0 10px}.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:16px;padding-bottom:40px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;overflow:hidden;display:flex;flex-direction:column}
.card .ph{aspect-ratio:4/3;background:#d9d7d0 center/cover no-repeat;position:relative}
.card .ph img{position:absolute;inset:0;width:100%%;height:100%%;object-fit:cover;display:block}.tag{position:absolute;left:10px;top:10px;background:var(--accent);color:#fff;border-radius:6px;padding:2px 8px;font-size:.75rem;font-weight:600}
.card .bd{padding:12px 14px}.card .pr{font-size:1.2rem;font-weight:700}.card .tt{font-size:.95rem;margin:2px 0}.card .lo{color:var(--mute);font-size:.85rem}
.meta{display:flex;gap:12px;flex-wrap:wrap;color:var(--mute);font-size:.85rem;margin-top:8px}
.hide{display:none!important}.more{display:block;margin:0 auto 40px}
.detail{display:grid;grid-template-columns:minmax(0,1.6fr) minmax(0,1fr);gap:24px;padding:20px 0 48px}
@media(max-width:820px){.detail{grid-template-columns:minmax(0,1fr)}.panel{position:static}}
.detail>*{min-width:0}img{max-width:100%%}.desc,h1{overflow-wrap:anywhere}h1{font-size:1.35rem}
.gal .main{aspect-ratio:4/3;background:#d9d7d0;border-radius:14px;overflow:hidden;position:relative}.gal .main img{position:absolute;inset:0;width:100%%;height:100%%;object-fit:cover}
.thumbs{display:flex;gap:8px;overflow-x:auto;padding:8px 0}.thumbs img{width:88px;height:66px;object-fit:cover;border-radius:8px;cursor:pointer;opacity:.7;flex:none}.thumbs img.on{opacity:1;outline:2px solid var(--accent)}
.panel{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px;position:sticky;top:12px;height:fit-content}
.panel .pr{font-size:1.7rem;font-weight:800}.facts{display:grid;grid-template-columns:repeat(2,1fr);gap:10px;margin:14px 0}
.facts div{background:var(--bg);border-radius:10px;padding:8px 10px;font-size:.9rem}.facts b{display:block;font-size:1.05rem}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0}.chips span{background:var(--bg);border:1px solid var(--line);border-radius:999px;padding:3px 10px;font-size:.82rem}
.desc{white-space:pre-line}h2{font-size:1.1rem;margin:22px 0 6px}footer{border-top:1px solid var(--line);color:var(--mute);font-size:.85rem;padding:22px 0 40px;margin-top:20px}
.contact{display:flex;flex-wrap:wrap;gap:8px 16px;margin-top:8px}.contact a{text-decoration:underline}
.btn.row{display:block;text-align:center;margin-top:8px}.btn.ghost.row{background:transparent}
.crumb{color:var(--mute);font-size:.88rem;padding-top:14px}.crumb a{text-decoration:underline}
"""

FILTER_JS = """
(function(){
var grid=document.getElementById('grid'),cards=[].slice.call(grid.children),F={},PAGE=24,shown=PAGE;
var ids=['f-negocio','f-tipo','f-bairro','f-min','f-max','f-quartos','f-ord'];
ids.forEach(function(i){var e=document.getElementById(i);F[i]=e;e.addEventListener('input',function(){shown=PAGE;apply()})});
function apply(){
 var neg=F['f-negocio'].value,tp=F['f-tipo'].value,bn=F['f-bairro'].value,
  mn=parseFloat(F['f-min'].value)||0,mx=parseFloat(F['f-max'].value)||1e12,q=parseInt(F['f-quartos'].value)||0,o=F['f-ord'].value;
 var list=cards.filter(function(c){var d=c.dataset,p=parseFloat(d.preco)||0;
  return (!neg||d.negocio==neg)&&(!tp||d.tipo==tp)&&(!bn||d.bairro==bn)&&(p===0||(p>=mn&&p<=mx))&&(parseInt(d.quartos)||0)>=q});
 list.sort(function(a,b){var pa=parseFloat(a.dataset.preco)||1e12,pb=parseFloat(b.dataset.preco)||1e12;
  if(o=='menor')return pa-pb;if(o=='maior')return (parseFloat(b.dataset.preco)||0)-(parseFloat(a.dataset.preco)||0);
  return a.dataset.ordem-b.dataset.ordem});
 cards.forEach(function(c){c.classList.add('hide')});
 list.forEach(function(c,i){grid.appendChild(c);if(i<shown)c.classList.remove('hide')});
 document.getElementById('count').textContent=list.length+(list.length==1?' imóvel encontrado':' imóveis encontrados');
 document.getElementById('more').classList.toggle('hide',list.length<=shown);
 document.getElementById('more').onclick=function(){shown+=PAGE;apply()};
}
apply();
})();
"""


PHONE_RE = re.compile(r"(?:\+?55\s?)?\(?\d{2}\)?[\s\-]?9?\d{4}[\s\-]?\d{4}")
CONTACT_WORDS = re.compile(r"agende|whats|zap|ligue|fale com|telefone|contato|e-?mail|@", re.I)


def clean_desc(text, enabled=True):
    """Tira da descrição do parceiro as linhas com telefone/WhatsApp, para o lead vir para o SEU contato."""
    if not enabled or not text:
        return text or ""
    keep = []
    for line in text.split("\n"):
        if "R$" not in line and (PHONE_RE.search(line) or CONTACT_WORDS.search(line)):
            continue
        keep.append(line)
    return "\n".join(keep).strip()


def _e(s):
    return html.escape("" if s is None else str(s), quote=True)


def _n(v):
    if v is None:
        return None
    return int(v) if float(v).is_integer() else v


def _area(v):
    """Área para exibir: 60.55 -> 61 | 1234.4 -> 1.234"""
    return f"{v:,.0f}".replace(",", ".")


def _slug(l):
    return slugify(f"{l['tipo']}-{l['negocio']}-{l['bairro'] or ''}-{l['cidade'] or ''}-{l['id']}")


def _src(f, prefix):
    """Foto do parceiro (endereço completo) fica como está; foto sua (pasta fotos/) ganha o prefixo da página."""
    return f if re.match(r"^(https?:)?//", f) else prefix + f


def _abs(f, dom):
    if re.match(r"^(https?:)?//", f):
        return f
    return f"{dom}/{f}" if dom else None


def _codigo(l):
    return l["id"].upper()


def _head(cfg, title, desc, canonical=None, image=None, extra=""):
    s = cfg["site"]
    og = (f'<meta property="og:title" content="{_e(title)}"><meta property="og:description" content="{_e(desc)}">'
          f'<meta property="og:type" content="website">')
    if image:
        og += f'<meta property="og:image" content="{_e(image)}">'
    if canonical:
        og += f'<link rel="canonical" href="{_e(canonical)}"><meta property="og:url" content="{_e(canonical)}">'
    gv = "".join(c for c in str(s.get("google_verificacao", "")) if c.isalnum() or c in "-_")
    if gv:
        og += f'<meta name="google-site-verification" content="{gv}">'
    return (f'<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{_e(title)}</title>'
            f'<meta name="description" content="{_e(desc)}">{og}<style>{CSS % {"cor": s.get("cor", "#0f5c4d")}}</style>{extra}</head>')


SOCIAL = (("instagram", "Instagram", "https://instagram.com/"), ("facebook", "Facebook", "https://facebook.com/"),
          ("youtube", "YouTube", "https://youtube.com/@"), ("tiktok", "TikTok", "https://tiktok.com/@"),
          ("linkedin", "LinkedIn", "https://linkedin.com/in/"))


def _social_url(base, v):
    """Aceita o endereço completo ou só o @usuário. Só deixa passar http/https."""
    v = str(v or "").strip()
    if not v:
        return None
    if re.match(r"^https?://", v, re.I):
        return v
    if re.match(r"^[a-z][a-z0-9+.-]*:", v, re.I):  # javascript:, data: etc.
        return None
    return base + v.lstrip("@/")


def fmt_phone(v):
    d = re.sub(r"\D", "", str(v or ""))
    if len(d) > 11 and d.startswith("55"):
        d = d[2:]
    if len(d) == 11:
        return f"({d[:2]}) {d[2:7]}-{d[7:]}"
    if len(d) == 10:
        return f"({d[:2]}) {d[2:6]}-{d[6:]}"
    return str(v or "")


def _tel(s):
    d = re.sub(r"\D", "", str(s.get("telefone") or ""))
    if not d:
        return None
    return "+" + (d if d.startswith("55") and len(d) > 11 else "55" + d)


def _contacts(s):
    """Telefone, e-mail e redes sociais para o rodapé (só o que estiver preenchido no config.json)."""
    links = []
    tel = _tel(s)
    if tel:
        links.append(f'<a href="tel:{_e(tel)}">{_e(fmt_phone(s["telefone"]))}</a>')
    if s.get("email") and "@" in str(s["email"]):
        links.append(f'<a href="mailto:{_e(s["email"])}">{_e(s["email"])}</a>')
    for key, label, base in SOCIAL:
        u = _social_url(base, s.get(key))
        if u:
            links.append(f'<a href="{_e(u)}" target="_blank" rel="noopener">{label}</a>')
    return f'<div class="contact">{"".join(links)}</div>' if links else ""


def _top(cfg, prefix):
    s = cfg["site"]
    wa = f"https://wa.me/{s['whatsapp']}"
    return (f'<header class="top"><div class="wrap"><a class="brand" href="{prefix}index.html">{_e(s["nome"])}</a>'
            f'<a class="btn wa" href="{wa}" target="_blank" rel="noopener">WhatsApp</a></div></header>')


def _footer(cfg):
    s = cfg["site"]
    return (f'<footer><div class="wrap">{_e(s["nome"])} · {_e(s.get("corretor", ""))} · {_e(s.get("creci", ""))}<br>'
            f'Valores e disponibilidade sujeitos a alteração. Consulte o corretor.{_contacts(s)}</div></footer>')


def _card(l, i, prefix):
    fotos = l["fotos"]
    img = (f'<img src="{_e(_src(fotos[0], prefix))}" alt="{_e(l["titulo"])}" loading="lazy" '
           f'onerror="this.style.display=\'none\'">') if fotos else ""
    meta = []
    if l["quartos"]:
        meta.append(f'🛏 {_n(l["quartos"])} quarto{"s" if l["quartos"] > 1 else ""}')
    if l["vagas"]:
        meta.append(f'🚗 {_n(l["vagas"])} vaga{"s" if l["vagas"] > 1 else ""}')
    area = l["area_construida"] or l["area_total"]
    if area:
        meta.append(f"📐 {_area(area)} m²")
    return (f'<a class="card" href="{prefix}imovel/{_slug(l)}.html" data-negocio="{_e(l["negocio"])}" '
            f'data-tipo="{_e(l["tipo"])}" data-bairro="{_e(l["bairro"])}" data-preco="{_n(l["preco"]) or 0}" '
            f'data-quartos="{_n(l["quartos"]) or 0}" data-ordem="{i}">'
            f'<div class="ph">{img}<span class="tag">{"Aluguel" if l["negocio"] == "aluguel" else "Venda"}</span></div>'
            f'<div class="bd"><div class="pr">{fmt_brl(l["preco"])}</div>'
            f'<div class="tt">{_e((l["tipo"] or "imóvel").capitalize())} em {_e(l["bairro"] or l["cidade"])}</div>'
            f'<div class="lo">{_e(l["cidade"])}/{_e(l["uf"])}</div>'
            f'<div class="meta">{"".join(f"<span>{m}</span>" for m in meta)}</div></div></a>')


def _index(cfg, rows):
    s = cfg["site"]
    tipos = sorted({r["tipo"] for r in rows if r["tipo"]})
    bairros = sorted({r["bairro"] for r in rows if r["bairro"]})
    opt = lambda vals, label: f'<option value="">{label}</option>' + "".join(
        f'<option value="{_e(v)}">{_e(v.capitalize() if label == "Todos os tipos" else v)}</option>' for v in vals)
    dom = s.get("dominio", "").rstrip("/")
    desc = f"Imóveis à venda e para alugar em {s.get('cidade_padrao', 'sua cidade')}: casas, apartamentos e terrenos. {s['nome']}."
    cards = "".join(_card(r, i, "") for i, r in enumerate(rows))
    return (_head(cfg, f"{s['nome']} — Imóveis em {s.get('cidade_padrao', '')}", desc, dom + "/" if dom else None)
            + f'<body>{_top(cfg, "")}<main class="wrap"><section class="hero"><h1>Encontre seu imóvel em {_e(s.get("cidade_padrao", ""))}</h1>'
              f'<p>{len(rows)} imóveis atualizados todos os dias.</p></section>'
              f'<form class="filters" onsubmit="return false">'
              f'<div><label>Negócio</label><select id="f-negocio"><option value="">Todos</option><option value="venda">Comprar</option><option value="aluguel">Alugar</option></select></div>'
              f'<div><label>Tipo</label><select id="f-tipo">{opt(tipos, "Todos os tipos")}</select></div>'
              f'<div><label>Bairro</label><select id="f-bairro">{opt(bairros, "Todos os bairros")}</select></div>'
              f'<div><label>Preço mínimo</label><input id="f-min" type="number" min="0" step="10000" placeholder="R$"></div>'
              f'<div><label>Preço máximo</label><input id="f-max" type="number" min="0" step="10000" placeholder="R$"></div>'
              f'<div><label>Quartos (mín.)</label><select id="f-quartos"><option value="">Qualquer</option><option>1</option><option>2</option><option>3</option><option>4</option></select></div>'
              f'<div><label>Ordenar</label><select id="f-ord"><option value="recentes">Mais recentes</option><option value="menor">Menor preço</option><option value="maior">Maior preço</option></select></div>'
              f'</form><p class="count" id="count"></p><div class="grid" id="grid">{cards}</div>'
              f'<button class="btn ghost more" id="more">Ver mais imóveis</button></main>{_footer(cfg)}<script>{FILTER_JS}</script></body></html>')


def _detail(cfg, l):
    s = cfg["site"]
    dom = s.get("dominio", "").rstrip("/")
    url = f"{dom}/imovel/{_slug(l)}.html" if dom else None
    fotos = [_src(f, "../") for f in l["fotos"]]
    fotos_abs = [x for x in (_abs(f, dom) for f in l["fotos"]) if x]
    tipo = (l["tipo"] or "imóvel").capitalize()
    titulo = f"{tipo} {'para alugar' if l['negocio'] == 'aluguel' else 'à venda'} em {l['bairro'] or l['cidade']}, {l['cidade']}/{l['uf']}"
    descricao = clean_desc(l["descricao"], s.get("limpar_contatos", True))
    desc = (descricao or titulo).replace("\n", " ")[:155]
    facts = []
    for lab, v, suf in (("Quartos", l["quartos"], ""), ("Suítes", l["suites"], ""), ("Banheiros", l["banheiros"], ""),
                        ("Vagas", l["vagas"], ""), ("Área construída", l["area_construida"], " m²"),
                        ("Terreno", l["area_total"], " m²")):
        if v:
            facts.append(f"<div>{lab}<b>{_area(v) if suf else _n(v)}{suf}</b></div>")
    chips = [c for c in (l["caracteristicas"] or [])]
    if l["financiamento"]:
        chips.append("Aceita financiamento")
    if l["mcmv"]:
        chips.append("Minha Casa Minha Vida")
    msg = f"Olá! Tenho interesse no imóvel {_codigo(l)} ({tipo} em {l['bairro'] or l['cidade']}). {url or ''}".strip()
    wa = f"https://wa.me/{s['whatsapp']}?text={quote(msg)}"
    gal = ""
    if fotos:
        thumbs = "".join(f'<img src="{_e(f)}" loading="lazy" class="{"on" if i == 0 else ""}" '
                         f'onclick="sw(this)" onerror="this.remove()">' for i, f in enumerate(fotos))
        gal = (f'<div class="gal"><div class="main"><img id="mainimg" src="{_e(fotos[0])}" alt="{_e(titulo)}"></div>'
               f'<div class="thumbs">{thumbs}</div></div>')
    ld = {"@context": "https://schema.org", "@type": "RealEstateListing", "name": titulo, "description": desc,
          "url": url, "image": fotos_abs[:5] or None,
          "offers": {"@type": "Offer", "priceCurrency": "BRL", "price": l["preco"]} if l["preco"] else None,
          "address": {"@type": "PostalAddress", "addressLocality": l["cidade"], "addressRegion": l["uf"],
                      "addressCountry": "BR"}}
    ld = {k: v for k, v in ld.items() if v}
    addr = ""
    if s.get("mostrar_endereco") and l["endereco"]:
        addr = f"{_e(l['endereco'])} — "
    body = (f'<body>{_top(cfg, "../")}<main class="wrap"><div class="crumb"><a href="../index.html">Imóveis</a> › {_e(l["bairro"] or l["cidade"])}</div>'
            f'<div class="detail"><div>{gal}<h1>{_e(titulo)}</h1>'
            f'<h2>Descrição</h2><div class="desc">{_e(descricao)}</div>'
            + (f'<h2>Características</h2><div class="chips">{"".join(f"<span>{_e(c)}</span>" for c in chips)}</div>' if chips else "")
            + f'<h2>Localização</h2><p>{addr}{_e(l["bairro"])} — {_e(l["cidade"])}/{_e(l["uf"])}</p></div>'
              f'<aside class="panel"><div class="pr">{fmt_brl(l["preco"])}</div><div style="color:var(--mute);font-size:.85rem">Cód. {_e(_codigo(l))}</div>'
              f'<div class="facts">{"".join(facts)}</div>'
              f'<a class="btn wa" style="display:block;text-align:center" href="{wa}" target="_blank" rel="noopener">Falar no WhatsApp</a>'
              + (f'<a class="btn ghost row" href="tel:{_e(_tel(s))}">Ligar {_e(fmt_phone(s["telefone"]))}</a>' if _tel(s) else "")
              + f'<button type="button" class="btn ghost row" style="width:100%" onclick="shareImovel()">Compartilhar este imóvel</button>'
              f'<p style="color:var(--mute);font-size:.8rem">{_e(s.get("corretor", ""))} · {_e(s.get("creci", ""))}</p></aside></div></main>'
              f'{_footer(cfg)}<script>function shareImovel(){{var t=document.title,u=location.href;'
              f'if(navigator.share){{navigator.share({{title:t,url:u}}).catch(function(){{}})}}'
              f'else{{window.open("https://wa.me/?text="+encodeURIComponent(t+" "+u),"_blank")}}}}'
              f'function sw(i){{document.getElementById("mainimg").src=i.src;'
              f'document.querySelectorAll(".thumbs img").forEach(function(x){{x.classList.remove("on")}});i.classList.add("on")}}</script></body></html>')
    # "<" escapado para um texto do parceiro com "</script>" não conseguir quebrar a página
    ld_json = json.dumps(ld, ensure_ascii=False).replace("<", "\\u003c")
    extra = f'<script type="application/ld+json">{ld_json}</script>'
    return _head(cfg, titulo, desc, url, fotos_abs[0] if fotos_abs else None, extra) + body


def generate(cfg, db, out_dir="public", ocultar=None, fotos_dir=None):
    out = Path(out_dir)
    if out.exists():
        shutil.rmtree(out)
    (out / "imovel").mkdir(parents=True)
    ocultar = {str(c).lower() for c in (ocultar or [])}
    fotos_dir = Path(fotos_dir) if fotos_dir else out.parent / "fotos"
    if fotos_dir.is_dir():
        shutil.copytree(fotos_dir, out / "fotos")
    rows = []
    for r in db.execute("SELECT * FROM listings WHERE ativo=1 ORDER BY first_seen DESC, id").fetchall():
        if r["id"].lower() in ocultar:
            continue
        d = dict(r)
        for c in ("caracteristicas", "fotos", "extra"):
            d[c] = json.loads(d[c] or "null") or ([] if c != "extra" else {})
        rows.append(d)
    esconder = {drop["id"] for _, drop in dedupe.find_pairs(rows, dedupe.order_from_cfg(cfg), dedupe.load_never(out.parent / "nao_juntar.txt"))}
    rows = [r for r in rows if r["id"] not in esconder]
    (out / "index.html").write_text(_index(cfg, rows), encoding="utf-8")
    for l in rows:
        (out / "imovel" / f"{_slug(l)}.html").write_text(_detail(cfg, l), encoding="utf-8")
    dom = cfg["site"].get("dominio", "").rstrip("/")
    if dom:
        urls = [f"{dom}/"] + [f"{dom}/imovel/{_slug(l)}.html" for l in rows]
        (out / "sitemap.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            + "".join(f"<url><loc>{_e(u)}</loc></url>" for u in urls) + "</urlset>", encoding="utf-8")
        (out / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {dom}/sitemap.xml\n", encoding="utf-8")
    return len(rows)
