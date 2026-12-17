"""Banco SQLite + lógica de comparação diária (novo, preço, baixado, divergência...)."""
import hashlib
import json
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS listings (
  id TEXT PRIMARY KEY, source TEXT, ref TEXT, url TEXT,
  tipo TEXT, negocio TEXT, titulo TEXT, bairro TEXT, cidade TEXT, uf TEXT, endereco TEXT, cep TEXT,
  preco REAL, preco_texto REAL, quartos INTEGER, suites INTEGER, banheiros INTEGER, vagas INTEGER,
  area_construida REAL, area_total REAL, descricao TEXT, caracteristicas TEXT, fotos TEXT,
  financiamento INTEGER, mcmv INTEGER,
  ativo INTEGER DEFAULT 1, missing_runs INTEGER DEFAULT 0,
  first_seen TEXT, last_seen TEXT, removed_at TEXT, content_hash TEXT, extra TEXT
);
CREATE TABLE IF NOT EXISTS price_history (id TEXT, data TEXT, preco REAL);
CREATE TABLE IF NOT EXISTS events (
  n INTEGER PRIMARY KEY AUTOINCREMENT, run_date TEXT, source TEXT, listing_id TEXT, kind TEXT, detail TEXT
);
"""
JSON_COLS = ("caracteristicas", "fotos", "extra")
COMPARE = ("tipo", "negocio", "bairro", "quartos", "banheiros", "vagas", "area_construida", "area_total")


def connect(path):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


def _hash(d):
    keys = ("titulo", "descricao", "tipo", "negocio", "bairro", "quartos", "banheiros", "vagas",
            "area_construida", "area_total")
    return hashlib.sha1(json.dumps([d.get(k) for k in keys], ensure_ascii=False).encode()).hexdigest()


def _row(d):
    r = dict(d)
    for c in JSON_COLS:
        r[c] = json.dumps(r.get(c), ensure_ascii=False)
    return r


def valid(d):
    """Descarta leituras vazias (página quebrada) para não sobrescrever dados bons."""
    return bool(d.get("ref")) and (d.get("preco") is not None or d.get("titulo"))


def sync_source(db, src, listings, seen_urls, failed_urls, today, min_ratio=0.5, missing_to_remove=2):
    """Aplica a leitura do dia de UMA fonte. Devolve lista de eventos.

    listings: dicts já lidos; seen_urls: URLs achadas na descoberta; failed_urls: URLs que não
    conseguimos baixar/ler (não contam como "saiu do ar").
    """
    sid = src["id"]
    events = []

    def ev(listing_id, kind, detail):
        events.append({"source": sid, "listing_id": listing_id, "kind": kind, "detail": detail})

    known_active = db.execute("SELECT COUNT(*) FROM listings WHERE source=? AND ativo=1", (sid,)).fetchone()[0]
    ok = [d for d in listings if valid(d)]

    # Proteção: se a descoberta falhou ou veio muito menor, NÃO baixa nada (evita apagar o site por erro).
    if not seen_urls:
        ev(None, "falha", "não consegui listar os imóveis do site (nada foi alterado)")
        return _save_events(db, today, events)
    skip_removal = False
    if known_active >= 6 and len(seen_urls) < known_active * min_ratio:
        ev(None, "falha", f"lista veio com {len(seen_urls)} imóveis contra {known_active} ativos; "
                          "não baixei nada por segurança")
        skip_removal = True

    seen_refs = set()
    for d in ok:
        lid = f"{sid}-{d['ref']}"
        seen_refs.add(d["ref"])
        d = dict(d, id=lid, source=sid)
        row = db.execute("SELECT * FROM listings WHERE id=?", (lid,)).fetchone()
        h = _hash(d)
        if row is None:
            r = _row(dict(d, ativo=1, missing_runs=0, first_seen=today, last_seen=today, removed_at=None,
                          content_hash=h))
            cols = ",".join(r)
            db.execute(f"INSERT INTO listings ({cols}) VALUES ({','.join('?' * len(r))})", list(r.values()))
            if d.get("preco") is not None:
                db.execute("INSERT INTO price_history VALUES (?,?,?)", (lid, today, d["preco"]))
            ev(lid, "novo", _brief(d))
            if _diverge(d):
                ev(lid, "divergencia", _div_text(d))
            continue

        # --- já existia ---
        if not row["ativo"]:
            ev(lid, "reativado", _brief(d))
        old_p, new_p = row["preco"], d.get("preco")
        if new_p is not None and (old_p is None or abs(new_p - old_p) >= 1):
            db.execute("INSERT INTO price_history VALUES (?,?,?)", (lid, today, new_p))
            if old_p is not None:
                ev(lid, "preco", json.dumps({"de": old_p, "para": new_p, "titulo": _brief(d)}, ensure_ascii=False))
        changed = [c for c in COMPARE if d.get(c) is not None and row[c] is not None and d.get(c) != row[c]]
        if row["content_hash"] != h and "descricao" not in changed and (d.get("descricao") or "") != (row["descricao"] or ""):
            changed.append("descricao")
        if changed:
            ev(lid, "alterado", json.dumps({"campos": changed, "titulo": _brief(d)}, ensure_ascii=False))
        if _diverge(d) and (row["preco"], row["preco_texto"]) != (d.get("preco"), d.get("preco_texto")):
            ev(lid, "divergencia", _div_text(d))

        fotos = d.get("fotos") or json.loads(row["fotos"] or "[]")  # não perde fotos se a leitura vier sem
        carac = d.get("caracteristicas") or json.loads(row["caracteristicas"] or "[]")
        new = dict(d, fotos=fotos, caracteristicas=carac)
        # campos vazios na leitura de hoje não apagam o que já tínhamos
        for k in COMPARE + ("bairro", "endereco", "cep", "suites", "financiamento", "mcmv", "preco_texto"):
            if new.get(k) is None and row[k] is not None:
                new[k] = row[k]
        r = _row(dict(new, ativo=1, missing_runs=0, last_seen=today, removed_at=None, content_hash=h))
        r.pop("first_seen", None)
        sets = ",".join(f"{k}=?" for k in r if k != "id")
        db.execute(f"UPDATE listings SET {sets} WHERE id=?", [v for k, v in r.items() if k != "id"] + [lid])

    # --- quem sumiu ---
    if not skip_removal:
        for row in db.execute("SELECT * FROM listings WHERE source=? AND ativo=1", (sid,)).fetchall():
            if row["ref"] in seen_refs or row["url"] in failed_urls:
                continue
            miss = row["missing_runs"] + 1
            if miss >= missing_to_remove:
                db.execute("UPDATE listings SET ativo=0, missing_runs=?, removed_at=? WHERE id=?",
                           (miss, today, row["id"]))
                ev(row["id"], "baixado", row["titulo"] or row["ref"])
            else:
                db.execute("UPDATE listings SET missing_runs=? WHERE id=?", (miss, row["id"]))
    return _save_events(db, today, events)


def _save_events(db, today, events):
    for e in events:
        db.execute("INSERT INTO events (run_date, source, listing_id, kind, detail) VALUES (?,?,?,?,?)",
                   (today, e["source"], e["listing_id"], e["kind"], e["detail"]))
    db.commit()
    return events


def _brief(d):
    bits = [d.get("tipo") or "imóvel", d.get("bairro") or ""]
    return " – ".join(b for b in (str(bits[0]).capitalize(), bits[1]) if b)


def _diverge(d):
    p, t = d.get("preco"), d.get("preco_texto")
    # diferença de R$ 1.000 ou mais (ex.: campo 426.000 x texto 430.000)
    return p is not None and t is not None and abs(p - t) >= 1000


def _div_text(d):
    return json.dumps({"campo": d.get("preco"), "descricao": d.get("preco_texto"), "titulo": _brief(d)},
                      ensure_ascii=False)
