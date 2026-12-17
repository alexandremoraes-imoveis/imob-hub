"""Imóveis SEUS, cadastrados à mão no arquivo meus_imoveis.json (fotos na pasta fotos/<código>/)."""
import json
import re
from pathlib import Path

IMG_EXT = {".jpg", ".jpeg", ".png", ".webp"}
NUM = ("preco", "quartos", "suites", "banheiros", "vagas", "area_construida", "area_total")


def _num(v):
    """Aceita 350000, "350.000", "R$ 350.000,00", "120,5" ou 120.5."""
    if v in (None, ""):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).replace("R$", "").replace(" ", "")
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", s):
        s = s.replace(".", "")
    return float(s)


def load(src, root):
    """Lê o arquivo e devolve (listings, urls). Erro no arquivo -> levanta ValueError com mensagem clara."""
    root = Path(root)
    path = root / src.get("arquivo", "meus_imoveis.json")
    if not path.exists():
        return [], []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as e:
        raise ValueError(f"o arquivo {path.name} tem um erro de digitação ({e}). Confira vírgulas e aspas.")
    if not isinstance(data, list):
        raise ValueError(f"o arquivo {path.name} precisa começar com [ e terminar com ]")
    out, urls = [], []
    for item in data:
        if not isinstance(item, dict) or item.get("ativo", True) is False:
            continue
        ref = str(item.get("codigo") or item.get("ref") or "").strip()
        if not ref or ref.upper().startswith("EXEMPLO"):
            continue
        d = {k: item.get(k) for k in ("titulo", "tipo", "negocio", "bairro", "cidade", "uf", "endereco", "cep",
                                      "descricao", "caracteristicas", "financiamento", "mcmv")}
        for k in NUM:
            d[k] = _num(item.get(k))
        for k in ("quartos", "suites", "banheiros", "vagas"):
            if d[k] is not None:
                d[k] = int(d[k])
        d["ref"] = ref
        d["tipo"] = (d["tipo"] or "casa").lower()
        d["negocio"] = (d["negocio"] or "venda").lower()
        d["cidade"] = d["cidade"] or src.get("cidade", "Araras")
        d["uf"] = d["uf"] or "SP"
        d["descricao"] = d["descricao"] or ""
        d["caracteristicas"] = list(d["caracteristicas"] or [])
        d["financiamento"] = 1 if d["financiamento"] else 0
        d["mcmv"] = 1 if d["mcmv"] else 0
        d["preco_texto"] = None
        fotos = item.get("fotos")
        if not fotos:
            pasta = root / "fotos" / ref
            fotos = ([f"fotos/{ref}/{p.name}" for p in sorted(pasta.iterdir()) if p.suffix.lower() in IMG_EXT]
                     if pasta.is_dir() else [])
        d["fotos"] = list(fotos)
        d["url"] = f"proprio:{ref}"
        out.append(d)
        urls.append(d["url"])
    return out, urls
