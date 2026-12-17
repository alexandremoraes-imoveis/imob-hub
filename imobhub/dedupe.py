"""Acha o MESMO imóvel anunciado por dois parceiros (ou por você e um parceiro) e escolhe qual mostrar.

Regra conservadora: só junta quando tudo que é conhecido bate. Na dúvida, mostra os dois.
"""
import json


def _close(a, b, tol):
    return a is not None and b is not None and a > 0 and abs(a - b) <= tol * max(a, b)


def _norm(s):
    return (s or "").strip().lower()


def same_property(a, b):
    if a["source"] == b["source"]:
        return False
    if _norm(a["negocio"]) != _norm(b["negocio"]) or _norm(a["tipo"]) != _norm(b["tipo"]):
        return False
    if not _norm(a["bairro"]) or _norm(a["bairro"]) != _norm(b["bairro"]):
        return False
    if not _close(a["preco"], b["preco"], 0.02):
        return False
    hits = 0
    for k in ("quartos", "vagas"):
        if a[k] is not None and b[k] is not None:
            if a[k] != b[k]:
                return False
            hits += 1
    for k in ("area_construida", "area_total"):
        if a[k] and b[k]:
            if not _close(a[k], b[k], 0.05):
                return False
            hits += 1
    return hits >= 2


def load_never(path):
    """nao_juntar.txt: uma linha por par que NÃO deve ser unido, ex.:  MC-196 AB-31266   (# comentário)."""
    never = set()
    try:
        lines = open(path, encoding="utf-8").read().splitlines()
    except OSError:
        return never
    for line in lines:
        codes = [c.lower() for c in line.split("#")[0].replace(",", " ").split()]
        if len(codes) == 2:
            never.add(frozenset(codes))
    return never


def find_pairs(rows, order, never=()):
    """rows: dicts de imóveis ativos. order: ids das fontes, da mais para a menos prioritária.
    Devolve lista de (manter, esconder), cada um um dict."""
    rank = {s: i for i, s in enumerate(order)}
    nfotos = lambda r: len(json.loads(r["fotos"])) if isinstance(r["fotos"], str) else len(r["fotos"] or [])
    pairs, hidden = [], set()
    for i, a in enumerate(rows):
        for b in rows[i + 1:]:
            if a["id"] in hidden or b["id"] in hidden or not same_property(a, b) \
                    or frozenset((a["id"].lower(), b["id"].lower())) in never:
                continue
            # quem fica: o que tem mais fotos; empatou -> fonte mais prioritária
            ka = (-nfotos(a), rank.get(a["source"], 99))
            kb = (-nfotos(b), rank.get(b["source"], 99))
            keep, drop = (a, b) if ka <= kb else (b, a)
            hidden.add(drop["id"])
            pairs.append((keep, drop))
    return pairs


def order_from_cfg(cfg):
    return ["meu"] + [s["id"] for s in cfg.get("sources", [])]
