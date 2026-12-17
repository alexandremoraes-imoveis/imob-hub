"""Testes com páginas SIMULADAS (montadas a partir do texto real visto em dez/2026).
Eles provam que a lógica funciona; não provam que o HTML real tem exatamente essa estrutura.
Para isso use:  python run.py --check <url> --tipo tecimob
"""
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from imobhub import notify, site, store
from imobhub.util import all_brl, price_in_text
from imobhub.sources import abitare, tecimob

IMG = "https://imagens.tecimob.com.br/media/8d6d563a-72e9-4626-abac-480744bc15ec/properties/e22ddd8a-5ea9-42cd-825c-c068db0a7c85/images/%s/outside/%s.webp"
URL = "https://minhacasaimoveisararas.com.br/imovel/casa-a-venda-no-bairro-jardim-jose-ometto-iii-em-araras-sp/196"


def tecimob_html(preco="R$ 426.000,00", fotos=("afe3", "bb12", "cc34")):
    imgs = "".join(f'<img src="{IMG % ("600x450", f)}"><img data-big="{IMG % ("1200x900", f)}">' for f in fotos)
    return f"""<html><head><title>x</title>
<meta property="og:title" content="Casa à venda no bairro Jardim José Ometto III em Araras/SP">
<meta property="og:image" content="{IMG % ("600x450", fotos[0])}"></head><body>
<nav><a>Início</a><a>Sobre</a><a>Financie</a></nav>
<div class="gallery">{imgs}</div>
<div><span>Pronto para morar</span><span>23 Fotos</span><div>{preco}</div><h1>Casa Jose ometto Araras</h1>
<p>Jardim José Ometto III - Araras/SP</p>
<div><b>3</b> Dormitórios</div><div><b>2</b> Garagens</div><div><b>202 m²</b> (Construída)</div>
<div><b>Pronto para morar</b> (Situação)</div></div>
<section><h2>Descrição do imóvel</h2><div><p>🏡Casa no Jd. José Ometto em Araras/SP</p><p>💰R$ 430.000,00</p>
<p>🛏️3 quartos</p><p>🏊Piscina</p><p><em>As informações estão sujeitas a alterações. Consulte o corretor responsável.</em></p></div></section>
<section><h2>Cômodos</h2><div><b>3</b> Dormitórios</div><div><b>1</b> Banheiro</div><div><b>2</b> Garagens</div><div><b>1</b> Área de serviço</div></section>
<section><h2>Áreas</h2><p>Área Construída: <b>202m²</b></p><p>Terreno Área Total: <b>360m²</b></p></section>
<section><h2>Características</h2><ul><li>Coleta seletiva de lixo</li><li>Cozinha americana</li><li>Piscina</li></ul></section>
<section><h2>Valores</h2><p>Aceita Financiamento: <b>Sim</b></p><p>Minha Casa Minha Vida: <b>Sim</b></p></section>
<section><h2>Outras Informações</h2><p>Referência: <b>196</b></p></section>
<section><h2>Localização</h2><p>Rua Abôndio Marchetti - Jardim José Ometto III - Araras/SP - 13606-226</p></section>
<h2>Conheça a cidade Araras</h2><script>var x="{IMG % ("300x225", "zz99")}";</script></body></html>"""


class TecimobParse(unittest.TestCase):
    def setUp(self):
        self.d = tecimob.parse(tecimob_html(), URL, {})

    def test_basicos(self):
        d = self.d
        self.assertEqual(d["ref"], "196")
        self.assertEqual(d["tipo"], "casa")
        self.assertEqual(d["negocio"], "venda")
        self.assertEqual(d["preco"], 426000.0)
        self.assertEqual(d["preco_texto"], 430000.0)  # divergência detectável
        self.assertEqual((d["quartos"], d["banheiros"], d["vagas"]), (3, 1, 2))
        self.assertEqual((d["area_construida"], d["area_total"]), (202.0, 360.0))

    def test_local_e_flags(self):
        d = self.d
        self.assertEqual(d["bairro"], "Jardim José Ometto III")
        self.assertEqual((d["cidade"], d["uf"], d["cep"]), ("Araras", "SP", "13606-226"))
        self.assertEqual(d["endereco"], "Rua Abôndio Marchetti")
        self.assertEqual((d["financiamento"], d["mcmv"]), (1, 1))

    def test_descricao_e_caracteristicas(self):
        self.assertIn("Casa no Jd. José Ometto", self.d["descricao"])
        self.assertNotIn("sujeitas a alterações", self.d["descricao"])
        self.assertEqual(self.d["caracteristicas"], ["Coleta seletiva de lixo", "Cozinha americana", "Piscina"])

    def test_fotos_prefere_maior_e_sem_duplicar(self):
        f = self.d["fotos"]
        self.assertEqual(len(f), 4)  # 3 fotos + 1 só do script (zz99)
        self.assertTrue(f[0].endswith("afe3.webp") and "1200x900" in f[0])

    def test_uma_garagem_no_singular(self):
        d = tecimob.parse(tecimob_html().replace("<b>2</b> Garagens", "<b>1</b> Garagem"), URL, {})
        self.assertEqual(d["vagas"], 1)

    def test_sitemap_ignora_url_sem_referencia(self):
        self.assertIsNone(tecimob.URL_RE.search("https://x.com/imovel/wwwminhacasaimoveisararascombr"))
        self.assertTrue(tecimob.URL_RE.search(URL))


class AbitareParse(unittest.TestCase):
    def test_pagina_como_a_real(self):
        """Reproduz a página real (dez/2026): visão geral com '0 Quartos', ficha com 'Quartas', fotos de outros
        anúncios, foto do corretor, link do Pinterest, CEP de outro card."""
        up = "https://abitareimobiliaria.com.br/wp-content/uploads"
        html = f"""<html><head><meta property="og:image" content="{up}/2026/08/IMG_4631-1920x790.jpg">
<meta property="og:title" content="Casa à venda no Jardim Belvedere – Araras/SP - Abitare"></head><body>
<h1>Casa à venda no Jardim Belvedere – Araras/SP</h1>
<a href="https://pinterest.com/pin/create/button/?url=https://abitareimobiliaria.com.br/estate_property/casa-a-venda-no-jardim-belvedere-araras-sp/&amp;media={up}/2026/08/IMG_4631.jpg">p</a>
<img src="{up}/2024/08/andre2.png">
<h3>Visão geral</h3><ul><li>0 Quartos</li><li>3 Banheiros</li><li>105 m2</li></ul>
<div>R$ 370.000</div>
<a href="/property_category/houses/">Casa</a><a href="/property_action_category/sales/">Venda</a>
<a href="/property_area/belvedere/">Belvedere</a><a href="/property_city/las-vegas/">Araras</a>
<div id="wpestate_property_description_section"><h3>*Descrição</h3><p>Casa em avenida comercial com 3 dormitórios, sendo 1 suíte, sala de TV e cozinha planejada.</p><p>165 m² de terreno</p><p>104,96 m² de construção</p></div>
<h3>Endereço do Imóvel</h3><div>Endereço: Avenida Padre Alarico Zacharias Cidade: Araras Bairro: Belvedere</div>
<h3>Detalhes da Acomodação</h3>
<div>ID da propriedade: 31266 Preço: R$ 370.000 Tamanho da propriedade: 105 m2 Tamanho do lote da propriedade: 165 m2 Quartas: 3 Banheiros: 3 Garagem: 1</div>
<h3>Facilidades e Características</h3><ul><li>Detalhes Exterior</li><li>Garagem coberta</li><li>Quintal</li><li>Detalhes no interior</li><li>Cozinha planejada</li><li>Utilidades</li><li>Outras funcionalidades</li></ul>
<h3>Mapa</h3>
<img src="{up}/2026/08/IMG_4631-scaled.jpg"><img src="{up}/2026/08/IMG_4631-105x70.jpg"><img src="{up}/2026/08/IMG_4694.jpg">
<img src="{up}/2026/08/IMG_4674.jpg"><img src="{up}/2026/08/IMG_4655-1.jpg">
<h3>Anúncios semelhantes</h3>
<div><img src="{up}/2026/08/IMG_5336-525x328.jpg"><img src="{up}/2026/10/Foto-5-525x328.png"><span>Rua Sebastião Camargo, 13607-191</span></div>
<a href="https://abitareimobiliaria.com.br/estate_property/casa-ampla/"><img src="{up}/2026/09/IMG_7874.jpg">R$ 860.000</a>
<img src="{up}/2024/07/giving-keys-apartment-owner-1-scaled.jpg"></body></html>"""
        d = abitare.parse(html, "https://abitareimobiliaria.com.br/estate_property/casa-a-venda-no-jardim-belvedere-araras-sp/", {})
        self.assertEqual(d["ref"], "31266")
        self.assertEqual(d["preco"], 370000.0)
        self.assertEqual((d["quartos"], d["suites"], d["banheiros"], d["vagas"]), (3, 1, 3, 1))  # banheiros NÃO é 105
        self.assertEqual((d["area_construida"], d["area_total"]), (104.96, 165.0))
        self.assertEqual(d["endereco"], "Avenida Padre Alarico Zacharias")
        self.assertIsNone(d["cep"])  # o CEP da página era de OUTRO imóvel
        self.assertEqual((d["bairro"], d["tipo"], d["negocio"]), ("Belvedere", "casa", "venda"))
        self.assertNotIn("Descrição", d["descricao"].split("\n")[0])
        self.assertEqual(d["caracteristicas"], ["Garagem coberta", "Quintal", "Cozinha planejada"])
        nomes = [f.rsplit("/", 1)[-1] for f in d["fotos"]]
        self.assertEqual(nomes, ["IMG_4631-scaled.jpg", "IMG_4694.jpg", "IMG_4674.jpg", "IMG_4655-1.jpg"])

    def test_galeria_pela_api_do_wordpress(self):
        up = "https://abitareimobiliaria.com.br/wp-content/uploads/2026/08"

        class R:
            status_code, headers, text = 200, {}, ""

            def json(self):
                return [{"id": 9, "source_url": f"{up}/IMG_4694.jpg", "menu_order": 2},
                        {"id": 7, "source_url": f"{up}/IMG_4631.jpg", "menu_order": 3},
                        {"id": 8, "source_url": f"{up}/IMG_4633.jpg", "menu_order": 1}]

        class S:
            def get(self, url, timeout=None, **kw):
                assert "parent" in kw["params"] and kw["params"]["parent"] == "31266"
                return R()

        d = {"ref": "31266", "fotos": [f"{up}/IMG_4631-scaled.jpg"]}
        d = abitare.enrich(d, S(), {"base_url": "https://abitareimobiliaria.com.br"}, 0)
        self.assertEqual([f.rsplit("/", 1)[-1] for f in d["fotos"]], ["IMG_4631.jpg", "IMG_4633.jpg", "IMG_4694.jpg"])

    def test_api_fechada_mantem_fotos_da_pagina(self):
        class S:
            def get(self, url, timeout=None, **kw):
                class R:
                    status_code = 403
                return R()

        d = {"ref": "1", "fotos": ["https://x/wp-content/uploads/2026/08/IMG_4631.jpg"]}
        out = abitare.enrich(d, S(), {"base_url": "https://x"}, 0)
        self.assertEqual(out["fotos"], ["https://x/wp-content/uploads/2026/08/IMG_4631.jpg"])

    def test_campos_principais(self):
        html = """<html><head><link rel='shortlink' href='https://abitareimobiliaria.com.br/?p=4521'>
<meta property="og:image" content="https://abitareimobiliaria.com.br/wp-content/uploads/2026/10/Foto-5-525x328.png">
<meta property="og:title" content="Casa Térrea com Piscina à Venda - Abitare"></head><body class="postid-4521">
<h1>Casa Térrea com Piscina à Venda no Jardim 8 de Abril – Araras/SP</h1><div>R$ 650.000</div>
<a href="/property_category/houses/">Casa</a><a href="/property_action_category/sales/">Venda</a>
<a href="/property_area/8-de-abril/">8 de abril</a><a href="/property_city/las-vegas/">Araras</a>
<div id="wpestate_property_description_section"><p>Casa térrea com 3 dormitórios e 2 suítes, 514,60 m² de terreno | 333 m² de construção. 2 vagas de garagem.</p></div>
<img src="https://abitareimobiliaria.com.br/wp-content/uploads/2026/10/Foto-5-525x328.png">
<img src="https://abitareimobiliaria.com.br/wp-content/uploads/2024/07/abitare_logo.png"></body></html>"""
        d = abitare.parse(html, "https://abitareimobiliaria.com.br/estate_property/casa-terrea-com-piscina/", {})
        self.assertEqual(d["ref"], "4521")
        self.assertEqual((d["tipo"], d["negocio"], d["bairro"], d["cidade"]), ("casa", "venda", "8 de abril", "Araras"))
        self.assertEqual(d["preco"], 650000.0)
        self.assertEqual((d["quartos"], d["suites"], d["vagas"]), (3, 2, 2))
        self.assertEqual((d["area_total"], d["area_construida"]), (514.6, 333.0))
        self.assertEqual(d["fotos"], ["https://abitareimobiliaria.com.br/wp-content/uploads/2026/10/Foto-5.png"])


def listing(ref, preco=300000, **kw):
    d = {"ref": ref, "url": f"https://x/imovel/{ref}", "tipo": "casa", "negocio": "venda", "titulo": f"Casa {ref}",
         "bairro": "Centro", "cidade": "Araras", "uf": "SP", "endereco": None, "cep": None, "preco": preco,
         "preco_texto": None, "quartos": 3, "suites": None, "banheiros": 1, "vagas": 2, "area_construida": 100.0,
         "area_total": 200.0, "descricao": "Boa casa", "caracteristicas": ["Piscina"], "fotos": ["https://f/1.jpg"],
         "financiamento": 1, "mcmv": 0, "extra": {}}
    d.update(kw)
    return d


SRC = {"id": "mc", "nome": "Minha Casa", "tipo": "tecimob"}


def kinds(events):
    return sorted(e["kind"] for e in events)


class PrecoNoTexto(unittest.TestCase):
    def test_mil_abreviado(self):
        self.assertEqual(all_brl("por apenas R$ 299 mil e IPTU R$ 85"), [299000.0, 85.0])

    def test_ignora_condominio_iptu_e_parcela(self):
        txt = "Condomínio R$ 800, IPTU R$ 1.200, parcela R$ 850. Valor R$ 629.000"
        self.assertEqual(price_in_text(txt, 599000), 629000.0)
        self.assertIsNone(price_in_text("Condomínio R$ 800 e IPTU R$ 1.200", 255000))

    def test_mil_igual_ao_campo_nao_diverge(self):
        self.assertEqual(price_in_text("R$ 299 mil", 299000), 299000.0)


class Sync(unittest.TestCase):
    def setUp(self):
        self.db = store.connect(":memory:")

    def run_day(self, day, items, failed=(), urls=None):
        urls = urls if urls is not None else [i["url"] for i in items]
        return store.sync_source(self.db, SRC, items, urls, set(failed), day, 0.5, 2)

    def seed(self, n=8):
        items = [listing(str(i)) for i in range(1, n + 1)]
        self.run_day("2026-12-01", items)
        return items

    def test_primeiro_dia_tudo_novo(self):
        ev = self.run_day("2026-12-01", [listing("1"), listing("2")])
        self.assertEqual(kinds(ev), ["novo", "novo"])

    def test_dia_sem_mudanca_nao_gera_evento(self):
        items = self.seed()
        self.assertEqual(self.run_day("2026-12-02", items), [])

    def test_preco_alterado(self):
        items = self.seed()
        items[2] = listing("3", preco=280000)
        ev = self.run_day("2026-12-02", items)
        self.assertEqual(kinds(ev), ["preco"])
        j = json.loads(ev[0]["detail"])
        self.assertEqual((j["de"], j["para"]), (300000, 280000))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM price_history WHERE id='mc-3'").fetchone()[0], 2)

    def test_baixa_so_na_segunda_ausencia(self):
        items = self.seed()
        sem7 = [i for i in items if i["ref"] != "7"]
        self.assertEqual(self.run_day("2026-12-02", sem7), [])  # 1ª vez: só observa
        self.assertEqual(self.db.execute("SELECT ativo FROM listings WHERE id='mc-7'").fetchone()[0], 1)
        ev = self.run_day("2026-12-03", sem7)
        self.assertEqual(kinds(ev), ["baixado"])
        self.assertEqual(self.db.execute("SELECT ativo FROM listings WHERE id='mc-7'").fetchone()[0], 0)

    def test_voltou_vira_reativado(self):
        items = self.seed()
        sem7 = [i for i in items if i["ref"] != "7"]
        self.run_day("2026-12-02", sem7)
        self.run_day("2026-12-03", sem7)
        ev = self.run_day("2026-12-04", items)
        self.assertEqual(kinds(ev), ["reativado"])

    def test_pagina_que_falhou_nao_conta_como_baixada(self):
        items = self.seed()
        sem7 = [i for i in items if i["ref"] != "7"]
        self.run_day("2026-12-02", sem7, failed=[items[6]["url"]])
        self.run_day("2026-12-03", sem7, failed=[items[6]["url"]])
        self.assertEqual(self.db.execute("SELECT ativo FROM listings WHERE id='mc-7'").fetchone()[0], 1)

    def test_site_fora_do_ar_nao_apaga_nada(self):
        self.seed()
        ev = self.run_day("2026-12-02", [], urls=[])
        self.assertEqual(kinds(ev), ["falha"])
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM listings WHERE ativo=1").fetchone()[0], 8)

    def test_lista_pela_metade_nao_baixa_ninguem(self):
        items = self.seed(10)
        for day in ("2026-12-02", "2026-12-03", "2026-12-04"):
            ev = self.run_day(day, items[:3])
        self.assertEqual(kinds(ev), ["falha"])
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM listings WHERE ativo=1").fetchone()[0], 10)

    def test_divergencia_de_preco_avisa_uma_vez(self):
        items = self.seed(2)
        items[0] = listing("1", preco=426000, preco_texto=430000)
        ev = self.run_day("2026-12-02", items)
        self.assertEqual(kinds(ev), ["divergencia", "preco"])
        self.assertEqual(self.run_day("2026-12-03", items), [])  # não repete todo dia

    def test_leitura_sem_fotos_nao_apaga_fotos(self):
        items = self.seed(2)
        items[0] = listing("1", fotos=[])
        self.run_day("2026-12-02", items)
        fotos = json.loads(self.db.execute("SELECT fotos FROM listings WHERE id='mc-1'").fetchone()[0])
        self.assertEqual(fotos, ["https://f/1.jpg"])

    def test_leitura_vazia_e_invalida(self):
        self.assertFalse(store.valid({"ref": "1", "preco": None, "titulo": ""}))


class Telegram(unittest.TestCase):
    def test_envio_telegram(self):
        import os
        from unittest import mock
        with mock.patch.dict(os.environ, {"TELEGRAM_TOKEN": "123:ABC"}), \
                mock.patch("imobhub.notify.requests.post") as post:
            post.return_value.status_code = 200
            ok, msg = notify.send({"provider": "telegram", "to": "999"}, "*Resumo* dos imóveis")
        self.assertTrue(ok)
        url = post.call_args[0][0]
        data = post.call_args[1]["data"]
        self.assertEqual(url, "https://api.telegram.org/bot123:ABC/sendMessage")
        self.assertEqual((data["chat_id"], data["text"]), ("999", "Resumo dos imóveis"))

    def test_sem_token_avisa(self):
        import os
        from unittest import mock
        with mock.patch.dict(os.environ, {}, clear=True):
            ok, msg = notify.send({"provider": "telegram", "to": "1"}, "x")
        self.assertFalse(ok)
        self.assertIn("TELEGRAM_TOKEN", msg)


class Saida(unittest.TestCase):
    def test_mensagem_whatsapp(self):
        db = store.connect(":memory:")
        items = [listing(str(i)) for i in range(1, 9)]
        store.sync_source(db, SRC, items, [i["url"] for i in items], set(), "2026-12-01")
        items[0] = listing("1", preco=280000)
        items.append(listing("9"))
        ev = store.sync_source(db, SRC, items, [i["url"] for i in items], set(), "2026-12-02")
        text, fail = notify.build_message(ev, [SRC], "2026-12-02", 9)
        self.assertIn("🆕 Novos (1)", text)
        self.assertIn("R$ 300.000 → R$ 280.000", text)
        self.assertIn("9 imóveis ativos", text)
        self.assertFalse(fail)

    def test_descricao_sem_contato_do_parceiro(self):
        txt = "🏡Casa no Jd. José Ometto\n💰R$ 430.000,00\n🛏️3 quartos\n📲Agende sua visita (19) 998231978\nÁrea 202m²"
        out = site.clean_desc(txt)
        self.assertNotIn("998231978", out)
        self.assertNotIn("Agende", out)
        self.assertIn("R$ 430.000,00", out)
        self.assertIn("3 quartos", out)
        self.assertIn("998231978", site.clean_desc(txt, enabled=False))

    def test_site_gerado(self):
        db = store.connect(":memory:")
        items = [listing("196", preco_texto=None, descricao="Linha 1\nLinha 2 <b>x</b>"), listing("7", tipo="apartamento")]
        store.sync_source(db, SRC, items, [i["url"] for i in items], set(), "2026-12-01")
        cfg = {"site": {"nome": "Teste Imóveis", "dominio": "https://exemplo.com.br", "whatsapp": "5519999999999",
                        "corretor": "A", "creci": "C", "cidade_padrao": "Araras", "cor": "#0f5c4d"}}
        with tempfile.TemporaryDirectory() as tmp:
            n = site.generate(cfg, db, tmp)
            self.assertEqual(n, 2)
            idx = (Path(tmp) / "index.html").read_text(encoding="utf-8")
            self.assertIn("R$ 300.000", idx)
            self.assertIn("100 m²", idx)  # área sem casas decimais
            self.assertEqual(site._area(60.55), "61")
            self.assertEqual(site._area(1234.4), "1.234")
            pages = list((Path(tmp) / "imovel").glob("*.html"))
            self.assertEqual(len(pages), 2)
            page = next(p for p in pages if "196" in p.name).read_text(encoding="utf-8")
            self.assertIn("wa.me/5519999999999?text=", page)
            self.assertIn("MC-196", page)
            self.assertNotIn("<b>x</b>", page)  # HTML do parceiro é escapado
            self.assertIn("application/ld+json", page)
            self.assertTrue((Path(tmp) / "sitemap.xml").exists())

    def test_ocultar_tira_do_site_sem_apagar_do_banco(self):
        db = store.connect(":memory:")
        items = [listing("196", preco_texto=None), listing("7", tipo="apartamento")]
        store.sync_source(db, SRC, items, [i["url"] for i in items], set(), "2026-12-01")
        cfg = {"site": {"nome": "T", "dominio": "", "whatsapp": "5519999999999", "corretor": "A", "creci": "C",
                        "cidade_padrao": "Araras"}}
        with tempfile.TemporaryDirectory() as tmp:
            n = site.generate(cfg, db, Path(tmp) / "public", ocultar={"MC-196"}, fotos_dir=Path(tmp) / "nada")
            self.assertEqual(n, 1)
            self.assertFalse(any("196" in p.name for p in (Path(tmp) / "public" / "imovel").glob("*.html")))
        self.assertEqual(db.execute("SELECT COUNT(*) FROM listings WHERE ativo=1").fetchone()[0], 2)


class MeusImoveis(unittest.TestCase):
    def _root(self, tmp, data):
        root = Path(tmp)
        (root / "meus_imoveis.json").write_text(json.dumps(data), encoding="utf-8")
        return root

    def test_le_arquivo_e_acha_fotos_na_pasta(self):
        from imobhub.sources import proprio
        with tempfile.TemporaryDirectory() as tmp:
            root = self._root(tmp, [
                {"codigo": "EXEMPLO-1", "preco": 1},
                {"codigo": "101", "tipo": "Casa", "bairro": "Centro", "preco": "R$ 350.000", "quartos": 3,
                 "area_construida": "120,5", "descricao": "Casa boa"},
                {"codigo": "102", "preco": 100000, "ativo": False}])
            (root / "fotos" / "101").mkdir(parents=True)
            (root / "fotos" / "101" / "2.jpg").write_bytes(b"x")
            (root / "fotos" / "101" / "1.JPG").write_bytes(b"x")
            ls, urls = proprio.load({"id": "meu"}, root)
            self.assertEqual(len(ls), 1)
            d = ls[0]
            self.assertEqual((d["ref"], d["preco"], d["quartos"], d["area_construida"]), ("101", 350000.0, 3, 120.5))
            self.assertEqual(d["fotos"], ["fotos/101/1.JPG", "fotos/101/2.jpg"])
            self.assertEqual((d["tipo"], d["negocio"], d["cidade"]), ("casa", "venda", "Araras"))
            self.assertTrue(store.valid(d))

    def test_erro_de_digitacao_da_mensagem_clara(self):
        from imobhub.sources import proprio
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "meus_imoveis.json").write_text('[{"codigo": "1" "preco": 2}]', encoding="utf-8")
            with self.assertRaises(ValueError) as cm:
                proprio.load({"id": "meu"}, tmp)
            self.assertIn("erro de digitação", str(cm.exception))

    def test_foto_propria_no_site(self):
        from imobhub.sources import proprio
        with tempfile.TemporaryDirectory() as tmp:
            root = self._root(tmp, [{"codigo": "101", "preco": 350000, "bairro": "Centro"}])
            (root / "fotos" / "101").mkdir(parents=True)
            (root / "fotos" / "101" / "1.jpg").write_bytes(b"x")
            ls, urls = proprio.load({"id": "meu"}, root)
            db = store.connect(":memory:")
            store.sync_source(db, {"id": "meu"}, ls, urls, set(), "2026-12-01")
            cfg = {"site": {"nome": "T", "dominio": "https://x.com", "whatsapp": "5519999999999", "corretor": "A",
                            "creci": "C", "cidade_padrao": "Araras"}}
            n = site.generate(cfg, db, root / "public")
            self.assertEqual(n, 1)
            self.assertTrue((root / "public" / "fotos" / "101" / "1.jpg").exists())
            idx = (root / "public" / "index.html").read_text(encoding="utf-8")
            self.assertIn('src="fotos/101/1.jpg"', idx)
            page = next((root / "public" / "imovel").glob("*.html")).read_text(encoding="utf-8")
            self.assertIn('src="../fotos/101/1.jpg"', page)
            self.assertIn("MEU-101", page)
            self.assertIn('"https://x.com/fotos/101/1.jpg"', page)


class Duplicados(unittest.TestCase):
    def _l(self, src, ref, **kw):
        d = dict(listing(ref), source=src, id=f"{src}-{ref}", preco=350000.0, bairro="Centro")
        d.update(kw)
        return d

    def test_mesmo_imovel_em_dois_parceiros(self):
        from imobhub import dedupe
        a = self._l("mc", "1", fotos=["x"])
        b = self._l("ab", "9", preco=352000.0, fotos=["x", "y", "z"])
        pairs = dedupe.find_pairs([a, b], ["meu", "mc", "ab"])
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0][0]["id"], "ab-9")  # tem mais fotos
        self.assertEqual(pairs[0][1]["id"], "mc-1")

    def test_empate_vence_a_fonte_prioritaria_e_meu_vence_parceiro(self):
        from imobhub import dedupe
        a, b = self._l("mc", "1"), self._l("meu", "5")
        self.assertEqual(dedupe.find_pairs([a, b], ["meu", "mc"])[0][0]["id"], "meu-5")

    def test_na_duvida_mostra_os_dois(self):
        from imobhub import dedupe
        a = self._l("mc", "1")
        for kw in ({"preco": 420000.0}, {"bairro": "Outro"}, {"quartos": 5}, {"tipo": "apartamento"},
                   {"area_construida": 300.0}):
            self.assertEqual(dedupe.find_pairs([a, self._l("ab", "9", **kw)], ["mc", "ab"]), [], kw)
        # mesma fonte nunca une
        self.assertEqual(dedupe.find_pairs([a, self._l("mc", "2")], ["mc"]), [])

    def test_nao_juntar_e_site(self):
        from imobhub import dedupe
        a, b = self._l("mc", "1"), self._l("ab", "9")
        never = {frozenset(("mc-1", "ab-9"))}
        self.assertEqual(dedupe.find_pairs([a, b], ["mc", "ab"], never), [])
        db = store.connect(":memory:")
        for src, ref in (("mc", "1"), ("ab", "9")):
            it = [listing(ref)]
            store.sync_source(db, {"id": src}, it, [i["url"] for i in it], set(), "2026-12-01")
        cfg = {"sources": [{"id": "mc"}, {"id": "ab"}],
               "site": {"nome": "T", "dominio": "", "whatsapp": "5519999999999", "corretor": "A", "creci": "C",
                        "cidade_padrao": "Araras"}}
        with tempfile.TemporaryDirectory() as tmp:
            pub = Path(tmp) / "public"
            self.assertEqual(site.generate(cfg, db, pub, fotos_dir=Path(tmp) / "x"), 1)
            (Path(tmp) / "nao_juntar.txt").write_text("MC-1 AB-9  # são diferentes\n", encoding="utf-8")
            self.assertEqual(site.generate(cfg, db, pub, fotos_dir=Path(tmp) / "x"), 2)


    def test_contatos_redes_e_compartilhar(self):
        db = store.connect(":memory:")
        it = [listing("196")]
        store.sync_source(db, {"id": "mc"}, it, [i["url"] for i in it], set(), "2026-12-01")
        cfg = {"sources": [{"id": "mc"}],
               "site": {"nome": "T", "dominio": "", "whatsapp": "5519999999999", "corretor": "A", "creci": "C",
                        "cidade_padrao": "Araras", "telefone": "5519997640216", "email": "a@b.com",
                        "instagram": "@alexandre.imoveis", "facebook": "https://facebook.com/alex",
                        "youtube": "javascript:alert(1)", "tiktok": ""}}
        with tempfile.TemporaryDirectory() as tmp:
            site.generate(cfg, db, Path(tmp) / "public", fotos_dir=Path(tmp) / "x")
            idx = (Path(tmp) / "public" / "index.html").read_text(encoding="utf-8")
            page = next((Path(tmp) / "public" / "imovel").glob("*.html")).read_text(encoding="utf-8")
        self.assertIn('href="tel:+5519997640216">(19) 99764-0216<', idx)
        self.assertIn("https://instagram.com/alexandre.imoveis", idx)
        self.assertIn("https://facebook.com/alex", idx)
        self.assertIn("mailto:a@b.com", idx)
        self.assertNotIn("javascript:", idx)
        self.assertNotIn("TikTok", idx)
        self.assertIn("shareImovel()", page)
        self.assertIn("Ligar (19) 99764-0216", page)
        self.assertEqual(site.fmt_phone("5519997640216"), "(19) 99764-0216")
        self.assertEqual(site.fmt_phone("1933334444"), "(19) 3333-4444")


if __name__ == "__main__":
    unittest.main(verbosity=2)


class GoogleVerif(unittest.TestCase):
    def test_meta_tag(self):
        import imobhub.site as S
        cfg = {"site": {"nome": "X", "google_verificacao": 'abc-123_X"><script>'}}
        h = S._head(cfg, "t", "d")
        self.assertIn('<meta name="google-site-verification" content="abc-123_Xscript">', h)
        self.assertNotIn("<script>", h)
        self.assertNotIn("google-site-verification", S._head({"site": {"nome": "X"}}, "t", "d"))
