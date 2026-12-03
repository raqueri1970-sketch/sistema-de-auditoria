# -*- coding: utf-8 -*-
"""Testes das REGRAS do agente (dados de teste servem so para verificar a logica, nunca para o painel).
Rodar:  python -m unittest discover -s testes -v   (dentro da pasta do minerador)"""
import os
import sys
import tempfile
import time
import unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import mm_agente as A  # noqa: E402
import mm_texto as T  # noqa: E402
import mm_loja as L  # noqa: E402


def ads(n, page="P1", chave="loja.com/products/x", dias=10, prefixo="a", link="https://loja.com/products/x",
        titulo="EMS foot massager for neuropathy", texto="Relieve foot pain at home"):
    ini = (date.today() - timedelta(days=dias)).isoformat()
    return [{"id": f"{prefixo}{i}", "grupo": f"{prefixo}{i}", "copias": 1, "inicio": ini, "ativo": True,
             "link_loja": link, "dominio": "loja.com", "titulo": titulo, "texto": texto, "produto": chave,
             "imagem": "", "page_id": page} for i in range(n)]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.ag = A.Agente(os.path.join(self.tmp, "t.db"), log=lambda *a: None)

    def tearDown(self):
        self.ag.db.close()

    def leitura(self, ts, lista, total=None, page="P1", nome="Loja X", info=None):
        self.ag.iniciar_coleta("teste", ts=ts)
        lid, comp = self.ag.registrar_leitura(page, nome, "US", len(lista) if total is None else total, lista,
                                              info or {"parou_natural": True}, ts=ts)
        self.ag.finalizar_coleta()
        self.ag.processar(analisar_lojas=False)
        return lid, comp

    def unidade(self, page="P1"):
        return dict(self.ag.q1("select * from unidades where page_id=?", page))


class TestConfiabilidade(Base):
    def test_leitura_incompleta_nao_entra_na_comparacao(self):
        t = time.time() - 3 * 86400
        self.leitura(t, ads(60))
        _, comp = self.leitura(t + 86400, ads(20), total=60)      # leu so 20 de 60 -> incompleta
        self.assertEqual(comp, 0)
        u = self.unidade()
        ss = A._uj(u["dados"])["ss"]
        self.assertIsNone(ss["movimento"])                          # nao calculou desativados
        self.assertEqual(len(self.ag.serie(u["id"])), 1)            # so 1 leitura comparavel

    def test_bloqueio_nao_vira_anuncio_desativado(self):
        t = time.time() - 2 * 86400
        self.leitura(t, ads(60))
        _, comp = self.leitura(t + 86400, [], total=0, info={"bloqueio": "temporarily blocked"})
        self.assertEqual(comp, 0)
        self.assertEqual(self.ag.q1("select count(*) n from anuncios where desativado_em is not null")["n"], 0)

    def test_crescimento_medido_e_desativados(self):
        t = time.time() - 4 * 86400
        self.leitura(t, ads(50))
        lista = ads(45) + ads(30, prefixo="b", dias=1)              # 5 sairam, 30 novos
        self.leitura(t + 3 * 86400, lista)
        ss = A._uj(self.unidade()["dados"])["ss"]
        self.assertFalse(ss["provisorio"])
        self.assertEqual(ss["movimento"]["desativados"], 5)
        self.assertEqual(ss["movimento"]["novos"], 30)
        self.assertEqual(ss["janelas"]["3d"]["abs"], 25)

    def test_drop_escalando_exige_historico(self):
        t = time.time()
        self.leitura(t, ads(80) + ads(40, prefixo="n", dias=2))
        u = self.unidade()
        self.assertNotIn(u["classificacao"], ("DROP ESCALANDO", "DROP EXPLODINDO"))

    def test_muitos_anuncios_caindo_nao_e_prioridade(self):
        t = time.time() - 8 * 86400
        self.leitura(t, ads(500))
        self.leitura(t + 7 * 86400, ads(380))
        u = self.unidade()
        self.assertIn(u["classificacao"], ("SINAIS DE SATURACAO", "DESACELERANDO", "DROP DESACELERANDO"))

    def test_oscilacao_pequena_e_estavel(self):
        t = time.time() - 4 * 86400
        self.leitura(t, ads(100))
        self.leitura(t + 3 * 86400, ads(102))
        self.assertEqual(self.unidade()["tendencia"], "ESTAVEL")

    def test_alta_recente_nao_e_desaceleracao(self):
        # serie real (Nail Exodus 02-03/12): 398 -> 350 -> 412 ; ultima alta forte nao pode virar "desacelerando"
        t = time.time() - 4 * 86400
        self.leitura(t, ads(398))
        self.leitura(t + 62 * 3600, ads(350))
        self.leitura(t + 95 * 3600, ads(350) + ads(62, prefixo="z", dias=1))
        self.assertNotIn("DESACELERANDO", self.unidade()["classificacao"])

    def test_radar_de_explosao(self):
        t = time.time() - 4 * 86400
        self.leitura(t, ads(12))
        self.leitura(t + 3 * 86400, ads(12) + ads(15, prefixo="r", dias=1))
        self.assertEqual(self.unidade()["classificacao"], "RADAR DE EXPLOSAO")

    def test_marca_famosa_nao_vira_oportunidade(self):
        t = time.time() - 4 * 86400
        lista = ads(60, titulo="Olay Regenerist face cream", link="https://olay.com/products/cream", chave="olay.com/products/cream")
        self.leitura(t, lista, nome="Olay")
        self.leitura(t + 3 * 86400, lista + ads(40, prefixo="o", dias=1, titulo="Olay Regenerist face cream",
                                                  link="https://olay.com/products/cream", chave="olay.com/products/cream"), nome="Olay")
        u = self.unidade()
        self.assertEqual(u["classificacao"], "MARCA FAMOSA (INSPIRACAO)")
        self.assertLessEqual(u["ds"] or 0, 30)

    def test_dropship_nao_penaliza_dado_ausente(self):
        t = time.time()
        self.leitura(t, ads(60))
        ds = A._uj(self.unidade()["dados"])["ds"]
        self.assertNotIn("fornecedor", ds["componentes"])           # nao pesquisado = fora da cobertura
        self.assertLess(ds["cobertura"], 1)

    def test_anunciante_grande_usa_total_da_meta_se_produto_dominante(self):
        t = time.time() - 4 * 86400
        self.leitura(t, ads(300), total=1000)                         # leitura parcial (300 de ~1000)
        self.leitura(t + 3 * 86400, ads(300, prefixo="g"), total=1400)
        ss = A._uj(self.unidade()["dados"])["ss"]
        self.assertFalse(ss["provisorio"])
        self.assertIn("informado pela Meta", ss["fonte_serie"])
        self.assertEqual(ss["janelas"]["3d"]["abs"], 400)
        self.assertIsNone(ss["movimento"])                            # desativados NAO sao inferidos
        self.assertNotEqual(self.unidade()["confianca"], "Alta")

    def test_rodada_refeita_nao_e_importada_duas_vezes(self):
        dig = A._digital(["1", "2", "3"])
        self.ag.iniciar_coleta("x", {"digital": dig})
        self.assertTrue(A.ja_importada(self.ag, dig))


class TestTexto(unittest.TestCase):
    def test_exclusoes(self):
        casos = {
            ("Vitamin D3 gummies", "", "https://x.com/products/g", "X"): False,
            ("Online course for back pain", "", "https://x.com/products/c", "X"): False,
            ("Memory foam pillow for neck pain", "", "https://x.com/products/p", "X"): False,
            ("", "", "", "GEMTESA® (vibegron)"): False,
            ("Compression socks for swollen legs", "", "https://x.com/products/s", "X"): True,
            ("Knee brace with heating", "", "https://x.com/products/k", "X"): True,
            ("Women's hoodie", "", "https://x.com/products/h", "X"): False,
            ("Full body shaper with compression", "", "https://x.com/products/b", "X"): False,
            ("Red light therapy mask", "", "https://x.com/products/m", "X"): True,
            # casos reais da auditoria da coleta de 02/12/2026
            ("Mic Plug And Play Endoscope Camera", "", "https://cresomall.com/products/mic", "Pickelect.y"): False,
            ("Essential Silver Shine Restoring Care Cream", "", "https://storevibee.com/products/y", "Baseballg"): False,
            ("Electric Nail Grinder with LED Light", "", "https://pawndify.com/products/g", "Complimenk/"): False,
            ("Book a free refit.", "", "https://goodfeet.com/", "The Good Feet Store"): False,
            ("Try Full Size Bottle Before You Buy", "", "https://lnk.to/Collagen", "True Wellness Pro"): False,
            ("Whitening Mouthwash Packets", "fresh breath", "https://perlalumiere.com/products/w", "Perla"): True,
            ("Electric nail file for thick toenails", "", "https://x.com/products/nail", "X"): True,
        }
        for args, esperado in casos.items():
            self.assertEqual(T.filtrar_segmento(*args)[0], esperado, args)

    def test_keywords_e_espanhol(self):
        ks = T.extrair_keywords("New EMS foot massager and red light therapy knee pads for knee pain")
        self.assertIn("ems foot massager", ks)
        self.assertEqual(T.traduzir_es("knee massager"), "masajeador de rodilla")

    def test_prazo_eua(self):
        txt = ("Domestic Shipping: orders are processed within 1 to 3 business days. United States: Standard: "
               "7 - 10 business days ($6.95). Expedited: 5 - 8 business days. Rest of the World: 7 - 14 business days. "
               "shipping shipping delivery")
        p = L.ler_prazos(txt)
        self.assertEqual((p["prazo_min"], p["prazo_max"]), (7, 10))


class TestPlano(Base):
    def test_plano_espanhol_e_exploracao(self):
        self.ag.semear_keywords()
        p = self.ag.planejar(n_buscas=20, n_monitor=5)
        self.assertEqual(len(p["itens"]), 20)
        self.assertGreaterEqual(p["resumo"]["espanhol"], 4)


if __name__ == "__main__":
    unittest.main()
