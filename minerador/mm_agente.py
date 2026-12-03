# -*- coding: utf-8 -*-
"""
AGENTE DE INTELIGENCIA do Minerador Meta Ads (DROP ESCALANDO)
==============================================================
Roda dentro do proprio minerador (sem API da Meta, sem MM Intelligence, sem IA externa).

Memoria permanente (SQLite: minerador_inteligencia.db):
  coletas      -> cada execucao do robo (status completa/parcial/falhou)
  leituras     -> cada pagina de anunciante lida (completa? total da Meta x lidos)
  anuncios     -> cada anuncio (id da Biblioteca) com 1a/ultima vez visto, inicio, criativo
  vistos       -> quais anuncios estavam ativos em cada leitura (base de novos/desativados)
  unidades     -> produto x anunciante (o que o ranking mede) + pontuacoes atuais
  produtos     -> produto unico (agrupa nomes/lojas diferentes do MESMO produto)
  snaps        -> historico de anuncios ativos por unidade (so de leituras completas = comparaveis)
  lojas, fornecedores, keywords, buscas, radar_*, eventos, auditoria, classif_hist

Regras de confiabilidade:
  * so compara leituras COMPLETAS (lidos ~= total informado pela Meta); falha/bloqueio nunca vira "desativado"
  * ausencia de resultado nao e ausencia de anuncio
  * sem historico suficiente => HISTORICO INSUFICIENTE (mostra o que se sabe pelas datas de inicio)
  * nenhum dado e inventado: campo sem evidencia fica vazio e sai da cobertura (nao penaliza)
"""
import json
import math
import os
import re
import sqlite3
import time
import hashlib
from collections import defaultdict
from datetime import date, datetime, timedelta

import mm_texto as T
import mm_loja as L

PASTA = os.path.dirname(os.path.abspath(__file__))
ARQ_DB = os.path.join(PASTA, "minerador_inteligencia.db")
PASTA_FOTOS = os.path.join(PASTA, "fotos_meta")

# Criterios (podem ser ajustados no config da tabela 'config')
CRIT = {
    "drop_min_anuncios": 50, "drop_min_ds": 75, "drop_min_ss": 80, "explodindo_min_ss": 90,
    "radar_min": 10, "radar_max": 49,
    "ruido_abs": 3, "ruido_pct": 0.05,          # oscilacao abaixo disso = estavel
    "completa_tolerancia": 0.85,                # lidos >= 85% do total da Meta => leitura completa
}
JANELAS = [("24h", 1), ("3d", 3), ("7d", 7), ("14d", 14), ("30d", 30)]

PESOS_DS = {"fornecedor": 30, "loja": 20, "concentracao": 15, "varias_lojas": 15, "criativos": 10, "logistica": 10}
PESOS_SS = {"crescimento": 35, "velocidade": 25, "criativos": 20, "permanencia": 15, "anunciantes": 5}

SCHEMA = """
create table if not exists config (chave text primary key, valor text);
create table if not exists coletas (id integer primary key, tipo text, inicio real, fim real, status text,
  n_buscas int default 0, n_leituras int default 0, n_completas int default 0, n_bloqueios int default 0,
  plano text, resumo text, fonte text default 'robo');
create table if not exists leituras (id integer primary key, coleta_id int, page_id text, anunciante text,
  pais text, ts real, total_meta int, lidos int, lidos_contados int, completa int, motivo text, origem text,
  keyword text, dor text);
create index if not exists ix_leit_page on leituras(page_id, ts);
create table if not exists anuncios (ad_id text primary key, page_id text, anunciante text, chave text,
  link_loja text, dominio text, titulo text, texto text, imagem text, video text, formato text, inicio text,
  grupo text, copias int, primeira_vista real, ultima_vista real, ultima_leitura_ativo int,
  desativado_em real, idioma text, foto_local text, dhash text);
create index if not exists ix_an_page on anuncios(page_id, chave);
create table if not exists vistos (leitura_id int, ad_id text, primary key (leitura_id, ad_id));
create table if not exists unidades (id text primary key, page_id text, chave text, produto_id text,
  anunciante text, nome text, dominio text, link_loja text, primeira_vista real, ultima_vista real,
  segmento_ok int, motivo_exclusao text, subnicho text, tecnologia text, marca_famosa text,
  ativos int, ds real, ds_cobertura real, ss real, ss_cobertura real, ss_provisorio int,
  classificacao text, tendencia text, confianca text, dados text, atualizado real);
create index if not exists ix_un_prod on unidades(produto_id);
create table if not exists produtos (id text primary key, nome text, subnicho text, tecnologia text,
  primeira_vista real, primeiro_anuncio text, lancamento text, fonte_lancamento text, imagem text,
  dhash text, keywords text, notas text, atualizado real);
create table if not exists produto_merges (de text primary key, para text, motivo text, ts real);
create table if not exists snaps (id integer primary key, leitura_id int, ts real, unidade_id text,
  produto_id text, page_id text, ativos int, novos_1 int, novos_3 int, novos_7 int, novos_14 int,
  novos_30 int, criativos int, comparavel int, fonte text);
create index if not exists ix_snap_un on snaps(unidade_id, ts);
create table if not exists classif_hist (unidade_id text, ts real, classificacao text, ds real, ss real,
  primary key (unidade_id, ts));
create table if not exists lojas (dominio text primary key, dados text, verificado_em real);
create table if not exists fornecedores (id integer primary key, produto_id text, ts real, status text,
  item_id text, url text, titulo text, loja text, preco text, avaliacao text, vendidos text, prazo text,
  envia_eua text, similaridade real, classe text, foto text, consulta text, metodo text);
create index if not exists ix_forn_prod on fornecedores(produto_id, ts);
create table if not exists forn_buscas (produto_id text primary key, ts real, status text, detalhe text);
create table if not exists keywords (termo text, pais text, idioma text, origem text, subnicho text,
  descoberta real, ativo int default 1, n_buscas int default 0, ultima_busca real, anunciantes_ult int,
  anuncios_meta_ult int, produtos text default '[]', relevancia real default 0, rendimentos text default '[]',
  primary key (termo, pais));
create table if not exists buscas (id integer primary key, coleta_id int, ts real, termo text, pais text,
  total_meta int, lidos int, anunciantes int, candidatos int, erro text, completa int);
create table if not exists radar_fontes (id text primary key, nome text, url text, tipo text, regiao text,
  categoria text, modo text, ativo int default 1, auto int default 0, status text, verificacoes text default '[]',
  confiavel int default 0, n_itens_ult int, ultima_verif real);
create table if not exists radar_itens (id text primary key, fonte_id text, titulo text, url text, imagem text,
  preco text, lancamento text, fonte_data text, primeira_vista real, subnicho text, tecnologia text,
  diferenciais text, keywords text, marca text);
create table if not exists eventos (id integer primary key, ts real, coleta_id int, nivel text, tipo text, msg text);
create table if not exists auditoria (id integer primary key, ts real, coleta_id int, tipo text, item text,
  ok int, detalhe text);
"""


def agora():
    return time.time()


def _j(x):
    return json.dumps(x, ensure_ascii=False, default=str)


def _uj(s, padrao=None):
    try:
        return json.loads(s) if s else padrao
    except Exception:
        return padrao


def contar(ads):
    """Mesma regra do minerador: conta copias do criativo sem contar duas vezes."""
    grupos, copias = defaultdict(set), {}
    for a in ads:
        g = a.get("grupo") or a["id"]
        grupos[g].add(a["id"])
        copias[g] = max(copias.get(g, 1), int(a.get("copias") or 1))
    return sum(max(len(ids), copias[g]) for g, ids in grupos.items())


def _dias(inicio):
    if not inicio:
        return None
    if isinstance(inicio, str):
        try:
            inicio = date.fromisoformat(inicio[:10])
        except ValueError:
            return None
    return (date.today() - inicio).days


# ---------------------------------------------------------------------------
# Imagem: hash perceptual (dHash 64 bits) para reconhecer a MESMA foto/criativo
# ---------------------------------------------------------------------------
def dhash(caminho):
    try:
        from PIL import Image
        with Image.open(caminho) as im:
            g = im.convert("L").resize((9, 8))
            px = list(g.getdata())
        bits = 0
        for y in range(8):
            for x in range(8):
                bits = (bits << 1) | (1 if px[y * 9 + x] > px[y * 9 + x + 1] else 0)
        return f"{bits:016x}"
    except Exception:
        return ""


def hamming(a, b):
    if not a or not b:
        return 64
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def baixar_imagem(url, destino):
    if not url or not url.startswith("http"):
        return ""
    if os.path.exists(destino) and os.path.getsize(destino) > 500:
        return destino
    import urllib.request
    try:
        req = urllib.request.Request(url, headers={"User-Agent": L.UA})
        with urllib.request.urlopen(req, timeout=20, context=L.SSL_CTX) as r:
            b = r.read(6_000_000)
        if len(b) < 500:
            return ""
        os.makedirs(os.path.dirname(destino), exist_ok=True)
        with open(destino, "wb") as f:
            f.write(b)
        try:
            from PIL import Image
            with Image.open(destino) as im:
                im = im.convert("RGB")
                im.thumbnail((600, 600))
                im.save(destino, "JPEG", quality=82)
        except Exception:
            pass
        return destino
    except Exception:
        return ""


# ---------------------------------------------------------------------------
class Agente:
    def __init__(self, caminho=ARQ_DB, log=print):
        self.caminho = caminho
        self.db = sqlite3.connect(caminho, timeout=60)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.log = log
        self.coleta_id = None

    # ------------------------------------------------------------------ util
    def q(self, sql, *p):
        return self.db.execute(sql, p).fetchall()

    def q1(self, sql, *p):
        r = self.db.execute(sql, p).fetchone()
        return r

    def x(self, sql, *p):
        return self.db.execute(sql, p)

    def commit(self):
        self.db.commit()

    def cfg(self, chave, padrao=None):
        r = self.q1("select valor from config where chave=?", chave)
        return _uj(r["valor"], padrao) if r else padrao

    def set_cfg(self, chave, valor):
        self.x("insert or replace into config values (?,?)", chave, _j(valor))
        self.commit()

    def evento(self, nivel, tipo, msg, coleta_id=None):
        self.x("insert into eventos (ts, coleta_id, nivel, tipo, msg) values (?,?,?,?,?)",
               agora(), coleta_id or self.coleta_id, nivel, tipo, str(msg)[:1000])
        self.commit()

    # ------------------------------------------------------------- coleta
    def iniciar_coleta(self, tipo, plano=None, ts=None, fonte="robo"):
        # coletas interrompidas (Chrome fechado, queda de energia...): aproveita o que foi lido
        for r in self.q("select id from coletas where status='em andamento' and fonte='robo'"):
            self.coleta_id = r["id"]
            try:
                self.processar(r["id"], analisar_lojas=False)
            except Exception as e:
                self.evento("erro", "coleta interrompida", str(e), r["id"])
            self.finalizar_coleta({"interrompida": True}, "interrompida")
        cur = self.x("insert into coletas (tipo, inicio, status, plano, fonte) values (?,?,?,?,?)",
                     tipo, ts or agora(), "em andamento", _j(plano or {}), fonte)
        self.commit()
        self.coleta_id = cur.lastrowid
        return self.coleta_id

    def registrar_busca(self, termo, pais, total_meta, lidos, anunciantes, candidatos, erro=None, completa=1, ts=None):
        self.x("insert into buscas (coleta_id, ts, termo, pais, total_meta, lidos, anunciantes, candidatos, erro, completa)"
               " values (?,?,?,?,?,?,?,?,?,?)", self.coleta_id, ts or agora(), termo, pais, total_meta, lidos,
               anunciantes, candidatos, erro, completa)
        if termo != "*":
            self.x("insert or ignore into keywords (termo, pais, idioma, origem, subnicho, descoberta) values (?,?,?,?,?,?)",
                   termo.lower(), pais, T.idioma(termo) if T.idioma(termo) != "?" else "en", "manual/lista",
                   T.subnicho(termo), ts or agora())
            if not erro:
                self.x("update keywords set n_buscas=n_buscas+1, ultima_busca=?, anunciantes_ult=?, anuncios_meta_ult=? "
                       "where termo=? and pais=?", ts or agora(), anunciantes, total_meta, termo.lower(), pais)
                if not lidos and not total_meta:
                    # busca sem nenhum anuncio: na 2a vez vazia, a palavra sai do rodizio (aprendizado)
                    k = self.q1("select rendimentos from keywords where termo=? and pais=?", termo.lower(), pais)
                    vazios = (_uj(k["rendimentos"], []) or []).count(-1) if k else 0
                    self.x("update keywords set rendimentos=?, ativo=? where termo=? and pais=?",
                           _j(((_uj(k["rendimentos"], []) or []) if k else []) + [-1]), 0 if vazios >= 1 else 1,
                           termo.lower(), pais)
        if erro:
            self.evento("erro", "busca", f"{termo}: {erro}")
        self.commit()

    def registrar_leitura(self, page_id, anunciante, pais, total_meta, ads, info=None, ts=None, keyword="", dor=""):
        """Grava a leitura da pagina de um anunciante. ads = lista normalizada pelo minerador.
        info = {'parou_natural': bool, 'bloqueio': str|None, 'rolagens': int}"""
        info = info or {}
        ts = ts or agora()
        ativos = [a for a in ads if a.get("ativo", True)]
        lidos = len({a["id"] for a in ativos})
        contados = contar(ativos) if ativos else 0
        if info.get("bloqueio"):
            completa, motivo = 0, f"bloqueio: {info['bloqueio']}"
        elif total_meta and contados >= CRIT["completa_tolerancia"] * total_meta:
            completa, motivo = 1, f"lidos {contados} de ~{total_meta} informados pela Meta"
        elif total_meta and lidos >= CRIT["completa_tolerancia"] * total_meta:
            completa, motivo = 1, f"lidos {lidos} anuncios de ~{total_meta}"
        elif not total_meta and info.get("parou_natural") and lidos:
            completa, motivo = 1, "Meta nao informou o total; rolagem chegou ao fim"
        elif not ativos:
            completa, motivo = 0, "nenhum anuncio lido (nao significa ausencia de anuncios)"
        else:
            completa, motivo = 0, f"incompleta: lidos {contados} de ~{total_meta or '?'}"
        cur = self.x("insert into leituras (coleta_id, page_id, anunciante, pais, ts, total_meta, lidos, lidos_contados,"
                     " completa, motivo, origem, keyword, dor) values (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     self.coleta_id, page_id, anunciante, pais, ts, total_meta or 0, lidos, contados, completa, motivo,
                     info.get("origem", "robo"), keyword, dor)
        lid = cur.lastrowid
        for a in ativos:
            ini = a.get("inicio")
            ini = ini.isoformat() if hasattr(ini, "isoformat") else (ini or None)
            self.x("""insert into anuncios (ad_id, page_id, anunciante, chave, link_loja, dominio, titulo, texto, imagem,
                      video, formato, inicio, grupo, copias, primeira_vista, ultima_vista, ultima_leitura_ativo, idioma)
                      values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                      on conflict(ad_id) do update set ultima_vista=excluded.ultima_vista,
                        ultima_leitura_ativo=excluded.ultima_leitura_ativo, copias=max(copias, excluded.copias),
                        imagem=coalesce(nullif(excluded.imagem,''), imagem), texto=coalesce(nullif(excluded.texto,''), texto),
                        titulo=coalesce(nullif(excluded.titulo,''), titulo), video=coalesce(nullif(excluded.video,''), video),
                        chave=excluded.chave, desativado_em=null""",
                   a["id"], page_id, anunciante, a.get("produto") or "", a.get("link_loja") or "", a.get("dominio") or "",
                   a.get("titulo") or "", a.get("texto") or "", a.get("imagem") or "", a.get("video") or "",
                   a.get("formato") or "", ini, a.get("grupo") or a["id"], int(a.get("copias") or 1), ts, ts, lid,
                   T.idioma((a.get("texto") or "") + " " + (a.get("titulo") or "")))
            self.x("insert or ignore into vistos values (?,?)", lid, a["id"])
        if info.get("bloqueio"):
            self.evento("bloqueio", "leitura", f"{anunciante} ({page_id}): {info['bloqueio']}")
        self.commit()
        return lid, completa

    def finalizar_coleta(self, resumo=None, status=None):
        c = self.q1("select count(*) n, sum(completa) c from leituras where coleta_id=?", self.coleta_id)
        nb = self.q1("select count(*) n from buscas where coleta_id=?", self.coleta_id)["n"]
        bl = self.q1("select count(*) n from eventos where coleta_id=? and nivel='bloqueio'", self.coleta_id)["n"]
        n, comp = c["n"] or 0, c["c"] or 0
        st = status or ("falhou" if n == 0 else "completa" if comp >= 0.7 * n and not bl else "parcial")
        ids = [r["ad_id"] for r in self.q("select v.ad_id from vistos v join leituras l on l.id=v.leitura_id where l.coleta_id=?",
                                          self.coleta_id)]
        if ids:
            self.x("update coletas set plano=json_set(coalesce(plano,'{}'), '$.digital', ?) where id=? and "
                   "json_extract(plano, '$.digital') is null", _digital(ids), self.coleta_id)
        self.x("update coletas set fim=?, status=?, n_buscas=?, n_leituras=?, n_completas=?, n_bloqueios=?, resumo=?"
               " where id=?", agora(), st, nb, n, comp, bl, _j(resumo or {}), self.coleta_id)
        self.commit()
        return st

    # --------------------------------------------------------- processamento
    def processar(self, coleta_id=None, analisar_lojas=True, max_lojas=60):
        """Transforma as leituras da coleta em unidades, snapshots, produtos agrupados e pontuacoes."""
        cid = coleta_id or self.coleta_id
        leits = self.q("select * from leituras where coleta_id=? order by ts", cid)
        tocadas = set()
        for le in leits:
            ads = [dict(r) for r in self.q(
                "select a.* from vistos v join anuncios a on a.ad_id=v.ad_id where v.leitura_id=?", le["id"])]
            por = defaultdict(list)
            for a in ads:
                por[a["chave"] or ("(sem link) " + (a["titulo"] or "")[:60].lower())].append(a)
            total_anunciante = contar([{"id": a["ad_id"], "grupo": a["grupo"], "copias": a["copias"]} for a in ads])
            for chave, lista in por.items():
                uid = self._unidade(le, chave, lista, total_anunciante)
                tocadas.add(uid)
        self.commit()
        self._agrupar_produtos()
        if analisar_lojas:
            self._analisar_lojas(tocadas, max_lojas)
        self.pontuar(tocadas)
        self.aprender_keywords(cid)
        return tocadas

    def _unidade(self, le, chave, lista, total_anunciante):
        uid = hashlib.sha1(f"{le['page_id']}|{chave}".encode()).hexdigest()[:14]
        dl = [{"id": a["ad_id"], "grupo": a["grupo"], "copias": a["copias"], "dias": _dias(a["inicio"])} for a in lista]
        ativos = contar(dl)
        nov = {n: contar([d for d in dl if d["dias"] is not None and d["dias"] <= dd]) for n, dd in
               (("1", 1), ("3", 3), ("7", 7), ("14", 14), ("30", 30))}
        criativos = len({d["grupo"] for d in dl})
        link = next((a["link_loja"] for a in lista if a["link_loja"]), "")
        titulos = [a["titulo"] for a in lista if T.nome_util(a["titulo"])]
        textos = " ".join(dict.fromkeys(a["texto"] for a in lista[:10] if a["texto"]))[:1500]
        nome = T.nome_de_slug(link) or (max(set(titulos), key=titulos.count) if titulos else "") or \
            (lista[0]["titulo"] or chave)[:90]
        ok, motivo = T.filtrar_segmento(" ".join(titulos[:3]) or nome, textos, link, le["anunciante"])
        marca = T.marca_famosa(le["anunciante"], L.dominio_base(lista[0]["dominio"] or ""), nome)
        sub = T.subnicho(nome, " ".join(titulos[:5]), textos)
        tecs = T.tecnologias(nome, " ".join(titulos[:5]), textos)
        ex = self.q1("select primeira_vista, produto_id from unidades where id=?", uid)
        pid = ex["produto_id"] if ex and ex["produto_id"] else None
        self.x("""insert into unidades (id, page_id, chave, produto_id, anunciante, nome, dominio, link_loja, primeira_vista,
                  ultima_vista, segmento_ok, motivo_exclusao, subnicho, tecnologia, marca_famosa, ativos, atualizado)
                  values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                  on conflict(id) do update set anunciante=excluded.anunciante, nome=excluded.nome,
                    dominio=excluded.dominio, link_loja=coalesce(nullif(excluded.link_loja,''), link_loja),
                    ultima_vista=excluded.ultima_vista, segmento_ok=excluded.segmento_ok,
                    motivo_exclusao=excluded.motivo_exclusao, subnicho=excluded.subnicho, tecnologia=excluded.tecnologia,
                    marca_famosa=excluded.marca_famosa, ativos=excluded.ativos, atualizado=excluded.atualizado""",
               uid, le["page_id"], chave, pid, le["anunciante"], nome, lista[0]["dominio"] or "", link,
               ex["primeira_vista"] if ex else le["ts"], le["ts"], 1 if ok else 0, motivo, sub, ", ".join(tecs), marca,
               ativos, agora())
        # concentracao: participacao deste produto nos anuncios ativos do anunciante (leitura atual)
        self.x("update unidades set dados=json_set(coalesce(dados,'{}'), '$.total_anunciante', ?, '$.leitura_completa', ?)"
               " where id=?", total_anunciante, le["completa"], uid)
        self.x("""insert into snaps (leitura_id, ts, unidade_id, page_id, ativos, novos_1, novos_3, novos_7, novos_14,
                  novos_30, criativos, comparavel, fonte) values (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
               le["id"], le["ts"], uid, le["page_id"], ativos, nov["1"], nov["3"], nov["7"], nov["14"], nov["30"],
               criativos, le["completa"], le["origem"] or "robo")
        return uid

    def reclassificar_textos(self):
        """Reaplica a base de conhecimento (filtro de segmento, subnicho, tecnologia, marca) a toda a memoria.
        Usado quando as regras de mm_texto.py evoluem - sem precisar minerar de novo."""
        n = 0
        for u in self.q("select id, page_id, chave, anunciante, nome, link_loja, dominio from unidades"):
            ads = self.q("select titulo, texto from anuncios where page_id=? and chave=? limit 10", u["page_id"], u["chave"])
            titulos = [a["titulo"] for a in ads if T.nome_util(a["titulo"])]
            textos = " ".join(dict.fromkeys(a["texto"] for a in ads if a["texto"]))[:1500]
            ok, motivo = T.filtrar_segmento(" ".join(titulos[:3]) or u["nome"], textos, u["link_loja"] or "", u["anunciante"])
            marca = T.marca_famosa(u["anunciante"], L.dominio_base(u["dominio"] or ""), u["nome"])
            sub = T.subnicho(u["nome"], " ".join(titulos[:5]), textos)
            tecs = T.tecnologias(u["nome"], " ".join(titulos[:5]), textos)
            self.x("update unidades set segmento_ok=?, motivo_exclusao=?, subnicho=?, tecnologia=?, marca_famosa=? where id=?",
                   1 if ok else 0, motivo, sub, ", ".join(tecs), marca, u["id"])
            n += 1
        self.commit()
        self._agrupar_produtos()
        self.pontuar([r["id"] for r in self.q("select id from unidades")])
        return n

    # ---------------------------------------------------- agrupamento
    def _agrupar_produtos(self):
        """Une unidades do MESMO produto: mesma pagina de produto (dominio+caminho), mesma foto (dHash) ou
        mesmo nome comercial + tecnologia. Nao une produtos so porque resolvem a mesma dor."""
        uns = [dict(r) for r in self.q("select id, page_id, chave, produto_id, nome, dominio, tecnologia, primeira_vista "
                                       "from unidades where segmento_ok=1 or produto_id is not null")]
        pai = {u["id"]: u["id"] for u in uns}

        def raiz(a):
            while pai[a] != a:
                pai[a] = pai[pai[a]]
                a = pai[a]
            return a

        def unir(a, b, motivo):
            ra, rb = raiz(a), raiz(b)
            if ra != rb:
                pai[rb] = ra
                motivos[(ra, rb)] = motivo

        motivos = {}
        # 1) mesma chave de produto (mesma pagina de produto) - inclui varias paginas do mesmo anunciante
        por_chave = defaultdict(list)
        for u in uns:
            if not u["chave"].startswith("(sem link)"):
                por_chave[u["chave"]].append(u["id"])
        for ids in por_chave.values():
            for o in ids[1:]:
                unir(ids[0], o, "mesma pagina de produto")
        # 2) mesma foto de criativo (dHash <= 6) entre lojas diferentes - via bandas (LSH)
        hs = self.q("select a.dhash, u.id uid from anuncios a join unidades u on u.page_id=a.page_id and u.chave=a.chave "
                    "where a.dhash is not null and a.dhash != ''")
        bandas = defaultdict(set)
        for r in hs:
            for i in range(4):
                bandas[(i, r["dhash"][i * 4:(i + 1) * 4])].add((r["dhash"], r["uid"]))
        vistos_par = set()
        for grupo in bandas.values():
            if len(grupo) < 2 or len(grupo) > 200:
                continue
            g = list(grupo)
            for i in range(len(g)):
                for j in range(i + 1, len(g)):
                    if g[i][1] == g[j][1] or (g[i][1], g[j][1]) in vistos_par:
                        continue
                    if hamming(g[i][0], g[j][0]) <= 6:
                        vistos_par.add((g[i][1], g[j][1]))
                        unir(g[i][1], g[j][1], "mesma foto de criativo (dHash)")
        # 3) mesmo nome comercial forte (slug/titulo) + mesma tecnologia, em lojas diferentes
        por_nome = defaultdict(list)
        for u in uns:
            tk = [t for t in T.tokens(u["nome"]) if not t.isdigit()]
            if len(tk) >= 3 and T._PROD_RX.search(u["nome"] or ""):
                por_nome[(" ".join(sorted(tk))[:80], u["tecnologia"] or "")].append(u["id"])
        for ids in por_nome.values():
            for o in ids[1:]:
                unir(ids[0], o, "mesmo nome de produto e tecnologia")
        # ids estaveis: o grupo herda o produto_id mais antigo ja existente
        grupos = defaultdict(list)
        for u in uns:
            grupos[raiz(u["id"])].append(u)
        for membros in grupos.values():
            existentes = sorted({m["produto_id"] for m in membros if m["produto_id"]},
                                key=lambda p: (self.q1("select primeira_vista from produtos where id=?", p) or {"primeira_vista": 9e18})["primeira_vista"] or 9e18)
            pid = existentes[0] if existentes else "P" + hashlib.sha1(min(m["id"] for m in membros).encode()).hexdigest()[:10]
            for velho in existentes[1:]:
                self.x("insert or replace into produto_merges values (?,?,?,?)", velho, pid, "agrupado com produto mais antigo", agora())
                self.x("update fornecedores set produto_id=? where produto_id=?", pid, velho)
                self.x("delete from produtos where id=?", velho)
            ref = max(membros, key=lambda m: len(m["nome"] or ""))
            pv = min(m["primeira_vista"] or agora() for m in membros)
            ids = [m["id"] for m in membros]
            self.x(f"update unidades set produto_id=? where id in ({','.join('?' * len(ids))})", pid, *ids)
            prim = self.q1(f"""select min(a.inicio) i from anuncios a join unidades u on u.page_id=a.page_id and u.chave=a.chave
                              where u.id in ({','.join('?' * len(ids))})""", *ids)["i"]
            self.x("""insert into produtos (id, nome, primeira_vista, primeiro_anuncio, atualizado) values (?,?,?,?,?)
                      on conflict(id) do update set nome=coalesce(produtos.nome, excluded.nome),
                        primeiro_anuncio=excluded.primeiro_anuncio, atualizado=excluded.atualizado,
                        primeira_vista=min(produtos.primeira_vista, excluded.primeira_vista)""",
                   pid, ref["nome"], pv, prim, agora())
        self.commit()

    # ------------------------------------------------------------- lojas
    def _analisar_lojas(self, uids, max_lojas):
        doms = {}
        for u in self.q(f"select link_loja, dominio, ativos from unidades where segmento_ok=1 and link_loja!='' and id in "
                        f"({','.join('?' * len(uids))}) order by ativos desc", *uids) if uids else []:
            d = (u["dominio"] or "").replace("www.", "")
            if d and d not in doms:
                doms[d] = u["link_loja"]
        fila = []
        for d, link in doms.items():
            r = self.q1("select verificado_em, dados from lojas where dominio=?", d)
            falhou = r is not None and bool((_uj(r["dados"], {}) or {}).get("erro") or not (_uj(r["dados"], {}) or {}).get("status_http"))
            if r and agora() - (r["verificado_em"] or 0) < (6 * 3600 if falhou else 7 * 86400):
                continue
            fila.append((d, link))
            if len(fila) >= max_lojas:
                break
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(8) as ex:
            for (d, _), dados in zip(fila, ex.map(lambda x: L.analisar_loja(x[1]), fila)):
                self.x("insert or replace into lojas values (?,?,?)", d, _j(dados), agora())
        self.commit()
        n = len(fila)
        if n:
            self.log(f"  Lojas analisadas (plataforma, catalogo, prazo de envio): {n}")

    def loja(self, dominio):
        r = self.q1("select dados from lojas where dominio=?", (dominio or "").replace("www.", ""))
        return _uj(r["dados"], {}) if r else {}

    # ---------------------------------------------------------- historico
    def serie(self, uid, so_comparaveis=True):
        return [dict(r) for r in self.q(
            "select ts, ativos, novos_7, criativos, comparavel, leitura_id, fonte from snaps where unidade_id=?"
            + (" and comparavel=1" if so_comparaveis else "") + " order by ts", uid)]

    def _janela(self, serie, dias):
        """Compara o snapshot atual com o snapshot comparavel mais proximo de 'dias' atras."""
        if len(serie) < 2:
            return None
        atual = serie[-1]
        alvo = atual["ts"] - dias * 86400
        cands = [s for s in serie[:-1] if atual["ts"] - s["ts"] >= 0.6 * dias * 86400 and s["ts"] >= alvo - dias * 86400]
        if not cands:
            return None
        ref = min(cands, key=lambda s: abs(s["ts"] - alvo))
        ab = atual["ativos"] - ref["ativos"]
        return {"de": ref["ativos"], "para": atual["ativos"], "abs": ab,
                "pct": round(100 * ab / ref["ativos"], 1) if ref["ativos"] else None,
                "horas": round((atual["ts"] - ref["ts"]) / 3600, 1), "ref_leitura": ref["leitura_id"],
                "atual_leitura": atual["leitura_id"]}

    def _movimento(self, uid, ref_leitura, atual_leitura):
        """Anuncios novos e desativados entre duas leituras COMPLETAS do mesmo anunciante."""
        un = self.q1("select page_id, chave from unidades where id=?", uid)

        def ids(lid):
            return {r["ad_id"] for r in self.q("select v.ad_id from vistos v join anuncios a on a.ad_id=v.ad_id "
                                               "where v.leitura_id=? and a.page_id=? and a.chave=?", lid, un["page_id"], un["chave"])}
        a, b = ids(ref_leitura), ids(atual_leitura)
        return {"novos": len(b - a), "desativados": len(a - b), "mantidos": len(a & b), "antes": len(a),
                "permanencia": round(len(a & b) / len(a), 3) if a else None}

    # ----------------------------------------------------------- pontuacao
    def pontuar(self, uids=None):
        alvo = uids if uids else [r["id"] for r in self.q("select id from unidades where segmento_ok=1")]
        prod_info = self._info_produtos()
        for uid in alvo:
            u = dict(self.q1("select * from unidades where id=?", uid) or {})
            if not u:
                continue
            ds = self._dropship(u, prod_info.get(u["produto_id"], {}))
            ss = self._scale(u, prod_info.get(u["produto_id"], {}))
            cl, tend = self._classificar(u, ds, ss)
            conf = self._confianca(u, ds, ss)
            dados = _uj(u.get("dados"), {}) or {}
            dados.update({"ds": ds, "ss": ss})
            self.x("""update unidades set ds=?, ds_cobertura=?, ss=?, ss_cobertura=?, ss_provisorio=?, classificacao=?,
                      tendencia=?, confianca=?, dados=?, atualizado=? where id=?""",
                   ds["score"], ds["cobertura"], ss["score"], ss["cobertura"], 1 if ss["provisorio"] else 0, cl, tend,
                   conf, _j(dados), agora(), uid)
            ult = self.q1("select classificacao from classif_hist where unidade_id=? order by ts desc limit 1", uid)
            if not ult or ult["classificacao"] != cl:
                self.x("insert or replace into classif_hist values (?,?,?,?,?)", uid, agora(), cl, ds["score"], ss["score"])
        self.commit()

    def _info_produtos(self):
        info = defaultdict(lambda: {"dominios": set(), "paginas": set(), "novos_anunciantes_7d": 0, "unidades": 0})
        for r in self.q("select produto_id, dominio, page_id, primeira_vista from unidades where produto_id is not null"
                        " and ultima_vista > ?", agora() - 30 * 86400):
            i = info[r["produto_id"]]
            i["dominios"].add(L.dominio_base(r["dominio"] or "") or "(sem site)")
            i["paginas"].add(r["page_id"])
            i["unidades"] += 1
            if r["primeira_vista"] and r["primeira_vista"] > agora() - 7 * 86400:
                i["novos_anunciantes_7d"] += 1
        # criativos replicados entre lojas independentes (mesmo dHash em dominios diferentes)
        for r in self.q("""select u.produto_id pid, count(distinct u.dominio) nd from anuncios a join unidades u
                           on u.page_id=a.page_id and u.chave=a.chave where a.dhash!='' and a.dhash is not null
                           group by u.produto_id, a.dhash having nd > 1"""):
            info[r["pid"]]["criativos_replicados"] = info[r["pid"]].get("criativos_replicados", 0) + 1
        for pid, i in info.items():
            f = self.q1("select status from forn_buscas where produto_id=?", pid)
            i["fornecedor_status"] = f["status"] if f else None
            melhor = self.q1("select classe, similaridade from fornecedores where produto_id=? order by similaridade desc limit 1", pid)
            i["fornecedor_melhor"] = dict(melhor) if melhor else None
        return info

    def _dropship(self, u, pinfo):
        comp, ev = {}, []
        dados = _uj(u.get("dados"), {}) or {}
        # 1) fornecedor
        st = pinfo.get("fornecedor_status")
        if st in ("identico", "semelhante", "nao_localizado"):
            comp["fornecedor"] = {"identico": 30, "semelhante": 18, "nao_localizado": 0}[st]
            ev.append({"identico": "Produto IDENTICO encontrado no AliExpress",
                       "semelhante": "Produto SEMELHANTE encontrado no AliExpress",
                       "nao_localizado": "Fornecedor nao localizado no AliExpress (nao elimina a oportunidade)"}[st])
        # 2) loja
        loja = self.loja(u["dominio"])
        p, cob, e = L.pontos_loja(loja, u.get("marca_famosa"))
        if cob:
            comp["loja"] = p
            ev += e
        # 3) concentracao
        tot = dados.get("total_anunciante")
        if tot and u["ativos"]:
            share = u["ativos"] / tot
            comp["concentracao"] = 15 if share >= 0.6 else 11 if share >= 0.4 else 6 if share >= 0.2 else 2
            ev.append(f"{round(100 * share)}% dos anuncios ativos do anunciante estao neste produto")
        # 4) varias lojas independentes
        nd = len(pinfo.get("dominios", set()) - {"(sem site)"})
        if pinfo:
            comp["varias_lojas"] = 15 if nd >= 5 else 11 if nd >= 3 else 7 if nd == 2 else 0
            ev.append(f"{nd} loja(s) independente(s) anunciando o mesmo produto" if nd else "Sem loja identificada")
        # 5) fotos/criativos replicados
        rep = pinfo.get("criativos_replicados", 0)
        tem_hash = self.q1("select count(*) n from anuncios where page_id=? and chave=? and dhash!='' and dhash is not null",
                           u["page_id"], u["chave"])["n"]
        fm = pinfo.get("fornecedor_melhor")
        if rep or (fm and fm.get("classe") == "identico"):
            comp["criativos"] = 10
            ev.append("Fotos/criativos iguais aos de outras lojas ou do fornecedor" if rep else
                      "Foto do anuncio igual a do fornecedor")
        elif tem_hash:
            comp["criativos"] = 0
        # 6) logistica
        p, cob, e = L.pontos_logistica(loja)
        if cob:
            comp["logistica"] = p
            ev += e
        coberto = sum(PESOS_DS[k] for k in comp)
        ganho = sum(comp.values())
        score = round(100 * ganho / coberto) if coberto else None
        positivos = sum(1 for k, v in comp.items() if v >= PESOS_DS[k] * 0.4)
        if score is not None and score >= 75 and positivos < 3:
            score = 74
            ev.append("Limitado a 74: menos de 3 sinais fortes (nenhum sinal isolado basta)")
        if u.get("marca_famosa"):
            score = min(score or 0, 30)
            ev.append(f"Marca famosa ({u['marca_famosa']}): inspiracao, nao revenda")
        cobertura = round(coberto / 100, 2)
        if coberto < 45:
            classe = "Evidencias insuficientes (nao classificado)"
        elif score >= 90:
            classe = "Probabilidade muito alta"
        elif score >= 75:
            classe = "Probabilidade alta"
        elif score >= 50:
            classe = "Probabilidade moderada"
        else:
            classe = "Probabilidade baixa"
        return {"score": score, "cobertura": cobertura, "classe": classe, "componentes": comp, "evidencias": ev}

    def _scale(self, u, pinfo):
        """Scale Score: so comportamento publicitario (nada de vendas/ROAS)."""
        uid = u["id"]
        serie = self.serie(uid)
        todas = self.serie(uid, so_comparaveis=False)
        atual = todas[-1] if todas else None
        comp, ev = {}, []
        jan = {n: self._janela(serie, d) for n, d in JANELAS} if serie else {}
        hist_ok = len(serie) >= 2 and (serie[-1]["ts"] - serie[0]["ts"]) >= 20 * 3600 and \
            atual and atual["leitura_id"] == serie[-1]["leitura_id"]
        fonte_serie = "leituras completas do produto"
        if not hist_ok and atual:
            # Anunciante grande (leitura parcial): usa o TOTAL de anuncios ativos que a propria Meta informa,
            # somente quando este produto concentra >= 70% dos anuncios do anunciante.
            dados_u = _uj(u.get("dados"), {}) or {}
            tot_amostra = dados_u.get("total_anunciante") or 0
            share = (u["ativos"] or 0) / tot_amostra if tot_amostra else 0
            if share >= 0.7:
                st = [dict(r) for r in self.q(
                    """select max(ts) ts, max(total_meta) ativos, max(id) leitura_id from leituras where page_id=?
                       and total_meta > 0 and (motivo not like 'bloqueio%') group by coleta_id order by ts""", u["page_id"])]
                ult_leit = self.q1("select max(id) i from leituras where page_id=?", u["page_id"])["i"]
                if len(st) >= 2 and st[-1]["ts"] - st[0]["ts"] >= 20 * 3600 and st[-1]["leitura_id"] == ult_leit:
                    serie, hist_ok = st, True
                    fonte_serie = f"total de anuncios ativos do anunciante informado pela Meta (produto = {round(100 * share)}% da amostra)"
                    jan = {n: self._janela(serie, d) for n, d in JANELAS}
        iniciados = {}
        if atual:
            s = self.q1("select * from snaps where leitura_id=? and unidade_id=?", atual["leitura_id"], uid)
            iniciados = {"24h": s["novos_1"], "3d": s["novos_3"], "7d": s["novos_7"], "14d": s["novos_14"], "30d": s["novos_30"]}
        mov = None
        base_produto = fonte_serie.startswith("leituras completas")
        if hist_ok:
            base = jan.get("7d") or jan.get("3d") or jan.get("14d") or jan.get("24h") or jan.get("30d")
            if base:
                ab, de = base["abs"], max(base["de"], 1)
                ruido = max(CRIT["ruido_abs"], CRIT["ruido_pct"] * de)
                pct = ab / de
                f = 0 if ab <= ruido else 0.5 * min(ab / 25, 1) + 0.5 * min(pct / 0.6, 1)
                comp["crescimento"] = round(35 * f, 1)
                ev.append(f"Anuncios ativos: {base['de']} -> {base['para']} em {base['horas']}h "
                          f"({'+' if ab >= 0 else ''}{ab}, {base['pct']}%) [fonte: {fonte_serie}]")
                mov = self._movimento(uid, base["ref_leitura"], base["atual_leitura"]) if base_produto else None
                if mov and mov["antes"]:
                    comp["permanencia"] = round(15 * (mov["permanencia"] or 0), 1)
                    ev.append(f"Permanencia: {mov['mantidos']} de {mov['antes']} anuncios anteriores seguem ativos; "
                              f"{mov['novos']} novos, {mov['desativados']} desativados")
            # consistencia: intervalos consecutivos com alta
            ult = serie[-6:]
            deltas = [b["ativos"] - a["ativos"] for a, b in zip(ult, ult[1:])]
            if deltas:
                sobe = sum(1 for d in deltas if d > CRIT["ruido_abs"])
                dias = max((ult[-1]["ts"] - ult[0]["ts"]) / 86400, 0.3)
                media = (ult[-1]["ativos"] - ult[0]["ativos"]) / dias
                ultima = deltas[-1] / max((ult[-1]["ts"] - ult[-2]["ts"]) / 86400, 0.3)
                comp["velocidade"] = round(15 * sobe / len(deltas) + (10 if ultima > 0 and ultima >= media else 0), 1)
                ev.append(f"{sobe} de {len(deltas)} intervalos com alta; ritmo recente {ultima:+.1f}/dia x media {media:+.1f}/dia")
        else:
            # PROVISORIO: so uma leitura comparavel -> usa as datas de inicio dos anuncios ATIVOS
            if atual and atual["ativos"]:
                n7, at = iniciados.get("7d") or 0, atual["ativos"]
                antes = max(at - n7, 0)
                pct = n7 / max(antes, 1)
                f = 0 if n7 <= CRIT["ruido_abs"] else 0.5 * min(n7 / 25, 1) + 0.5 * min(pct / 0.6, 1)
                comp["crescimento"] = round(35 * f, 1)
                ev.append(f"{n7} dos {at} anuncios ativos comecaram nos ultimos 7 dias (pelas datas de inicio; "
                          "anuncios desativados no periodo nao aparecem)")
                n3, n14 = iniciados.get("3d") or 0, iniciados.get("14d") or 0
                r3 = n3 / 3
                r_ant = max(n14 - n3, 0) / 11
                comp["velocidade"] = round(25 * (0.5 * min(r3 / max(r_ant, 0.5), 2) / 2 + (0.5 if n3 >= 3 and r3 >= r_ant else 0)), 1)
                ev.append(f"Ritmo de novos anuncios: {r3:.1f}/dia (ultimos 3 dias) x {r_ant:.1f}/dia (dias 4-14)")
        # criativos distintos novos (grupos de copias da Meta com inicio <= 7 dias)
        if atual:
            g = self.q1("""select count(distinct a.grupo) n from vistos v join anuncios a on a.ad_id=v.ad_id
                           where v.leitura_id=? and a.page_id=? and a.chave=? and a.inicio >= ?""",
                        atual["leitura_id"], u["page_id"], u["chave"], (date.today() - timedelta(days=7)).isoformat())["n"]
            comp["criativos"] = round(20 * min(g / 12, 1), 1)
            ev.append(f"{g} criativos distintos novos (7 dias)")
        if pinfo and hist_ok:
            na = pinfo.get("novos_anunciantes_7d", 0)
            comp["anunciantes"] = 5 if na >= 2 else 2.5 if na == 1 else 0
            ev.append(f"{na} anunciante(s) novo(s) no mesmo produto em 7 dias")
        coberto = sum(PESOS_SS[k] for k in comp)
        score = round(100 * sum(comp.values()) / coberto) if coberto else None
        return {"score": score, "cobertura": round(coberto / 100, 2), "provisorio": not hist_ok, "fonte_serie": fonte_serie,
                "componentes": comp, "evidencias": ev, "janelas": jan, "iniciados": iniciados, "movimento": mov,
                "n_leituras_comparaveis": len(serie)}

    def _tendencia(self, ss):
        jan = ss["janelas"]
        j3, j7, j14 = jan.get("3d") or jan.get("24h"), jan.get("7d"), jan.get("14d")
        base = j7 or j3 or j14
        if not base:
            return "HISTORICO INSUFICIENTE"
        ruido = lambda j: max(CRIT["ruido_abs"], CRIT["ruido_pct"] * max(j["de"], 1))
        sobe = lambda j: j and j["abs"] > ruido(j)
        cai = lambda j: j and j["abs"] < -ruido(j)
        mov = ss.get("movimento") or {}
        if (j7 and j7["pct"] is not None and j7["pct"] <= -15 and cai(j3 or j7)) or \
           (mov.get("antes") and mov["desativados"] >= 0.3 * mov["antes"] and mov["novos"] < 0.1 * mov["antes"]):
            return "SINAIS DE SATURACAO"
        j24 = jan.get("24h")
        recente_sobe = bool(j24 and sobe(j24))   # a alta mais recente impede rotular como desaceleracao
        if not recente_sobe and ((sobe(j14) or sobe(j7)) and (j3 and not sobe(j3)) or (cai(j3) and not cai(j7 or j3))):
            return "DESACELERANDO"
        if sobe(j3 or base) and j3 and j3["pct"] is not None and j3["pct"] >= 25:
            return "EXPLODINDO"
        if sobe(base):
            return "ESCALANDO"
        if cai(base) and not recente_sobe:
            return "DESACELERANDO"
        return "ESTAVEL"

    def _classificar(self, u, ds, ss):
        if not u.get("segmento_ok"):
            return "FORA DO SEGMENTO", ""
        tend = self._tendencia(ss) if not ss["provisorio"] else "HISTORICO INSUFICIENTE"
        at = u["ativos"] or 0
        dsv, ssv = ds["score"] or 0, ss["score"] or 0
        drop = at >= CRIT["drop_min_anuncios"] and ds["score"] is not None and dsv >= CRIT["drop_min_ds"]
        radar_prov = ss["provisorio"] and (ss["iniciados"].get("7d") or 0) >= max(6, 0.4 * at) and \
            (ss["iniciados"].get("3d") or 0) >= 3
        radar_hist = False
        j = ss["janelas"].get("7d") or ss["janelas"].get("3d")
        if j and not ss["provisorio"] and j["abs"] >= 5 and (j["pct"] or 0) >= 30:
            radar_hist = True
        if drop:
            if tend == "HISTORICO INSUFICIENTE":
                return "HISTORICO INSUFICIENTE", tend
            if tend == "EXPLODINDO" and ssv >= CRIT["explodindo_min_ss"]:
                return "DROP EXPLODINDO", tend
            if tend in ("EXPLODINDO", "ESCALANDO") and ssv >= CRIT["drop_min_ss"]:
                return "DROP ESCALANDO", tend
            if tend == "SINAIS DE SATURACAO":
                return "SINAIS DE SATURACAO", tend
            if tend == "DESACELERANDO":
                return "DROP DESACELERANDO", tend
            return "DROP ESTAVEL", tend
        if u.get("marca_famosa"):
            return "MARCA FAMOSA (INSPIRACAO)", tend
        if CRIT["radar_min"] <= at <= CRIT["radar_max"] and (radar_hist or radar_prov):
            return "RADAR DE EXPLOSAO", tend
        ref = (ss["janelas"].get("7d") or ss["janelas"].get("3d") or ss["janelas"].get("14d") or {}).get("de") or at
        if tend == "SINAIS DE SATURACAO" and ref >= CRIT["radar_min"]:
            return "SINAIS DE SATURACAO", tend
        if tend == "DESACELERANDO" and ref >= CRIT["radar_min"]:
            return "DESACELERANDO", tend
        if tend in ("EXPLODINDO", "ESCALANDO") and at >= CRIT["drop_min_anuncios"]:
            # escala real, mas o dropshipping ainda nao foi comprovado (DS < 75 ou sem evidencias)
            return "ESCALANDO - DROPSHIPPING NAO CONFIRMADO", tend
        if ss["provisorio"]:
            return "HISTORICO INSUFICIENTE", tend
        return "EM OBSERVACAO", tend

    def _confianca(self, u, ds, ss):
        dados = _uj(u.get("dados"), {}) or {}
        completa = dados.get("leitura_completa")
        n = ss.get("n_leituras_comparaveis", 0)
        if not ss["provisorio"] and not (ss.get("fonte_serie") or "").startswith("leituras completas"):
            return "Media" if n >= 3 and ds["cobertura"] >= 0.5 else "Baixa"
        if completa and n >= 3 and ds["cobertura"] >= 0.7:
            return "Alta"
        if completa and (n >= 2 or ds["cobertura"] >= 0.5):
            return "Media"
        return "Baixa"

    # ------------------------------------------------------- fornecedores
    def pendentes_fornecedor(self, n=10, dias_refazer=7):
        """Produtos com sinais fortes que ainda nao tem pesquisa recente no AliExpress."""
        rows = self.q("""select u.produto_id pid, max(u.ativos) at, max(coalesce(u.ss,0)) ss, max(coalesce(u.ds,0)) ds,
                         max(u.classificacao) cl from unidades u where u.segmento_ok=1 and u.produto_id is not null
                         and (u.marca_famosa is null or u.marca_famosa='') and u.ultima_vista > ?
                         group by u.produto_id""", agora() - 3 * 86400)
        out = []
        for r in rows:
            f = self.q1("select ts from forn_buscas where produto_id=?", r["pid"])
            if f and agora() - f["ts"] < dias_refazer * 86400:
                continue
            prio = (r["at"] or 0) * 0.5 + (r["ss"] or 0) + (r["ds"] or 0) * 0.6
            if (r["at"] or 0) >= 10 and ((r["ss"] or 0) >= 40 or (r["ds"] or 0) >= 50):
                out.append((prio, r["pid"]))
        out.sort(reverse=True)
        res = []
        for _, pid in out:
            info = self.info_para_fornecedor(pid)
            if info["consultas"] or info["imagens"] or info["imagem_loja"]:
                res.append(info)
            else:
                self.x("insert or replace into forn_buscas values (?,?,?,?)", pid, agora(), "sem_consulta",
                       "nao ha descricao de produto suficiente (titulos de oferta/advertorial) para pesquisar")
            if len(res) >= n:
                break
        self.commit()
        return res

    def info_para_fornecedor(self, pid):
        u = self.q1("select * from unidades where produto_id=? order by ativos desc limit 1", pid)
        loja = self.loja(u["dominio"]) if u else {}
        ads = self.q("select ad_id, imagem, foto_local, dhash, titulo, texto from anuncios where page_id=? and chave=? "
                     "order by copias desc limit 6", u["page_id"], u["chave"]) if u else []
        textos = " ".join([(loja.get("produto_titulo") or ""), u["nome"] or ""] + [a["titulo"] or "" for a in ads])
        kws = T.extrair_keywords(textos + " " + " ".join((a["texto"] or "")[:300] for a in ads), 6)
        nome = loja.get("produto_titulo") or u["nome"]
        consultas = []
        base = [loja.get("produto_titulo") or "", T.nome_de_slug(u["link_loja"] or ""), u["nome"] or ""]
        for c in base + kws:
            if not c or not T._PROD_RX.search(c):
                continue   # titulo de advertorial/oferta nao descreve o produto
            c = re.sub(r"\b(the|official|original|new|\d+% off)\b", " ", (c or "").lower())
            if T.marca_famosa(c):
                continue
            c = " ".join(T.tokens(c)[:6])
            if c and c not in consultas and len(c.split()) >= 2:
                consultas.append(c)
        return {"produto_id": pid, "nome": nome, "consultas": consultas[:3], "tecnologia": u["tecnologia"],
                "imagem_loja": loja.get("imagem_produto") or "",
                "imagens": [a["foto_local"] or a["imagem"] for a in ads if a["foto_local"] or a["imagem"]][:4],
                "dhashes": [a["dhash"] for a in ads if a["dhash"]]}

    def salvar_fornecedores(self, pid, status, itens, detalhe=""):
        self.x("insert or replace into forn_buscas values (?,?,?,?)", pid, agora(), status, detalhe[:500])
        self.x("delete from fornecedores where produto_id=?", pid)
        for it in itens:
            self.x("""insert into fornecedores (produto_id, ts, status, item_id, url, titulo, loja, preco, avaliacao, vendidos,
                      prazo, envia_eua, similaridade, classe, foto, consulta, metodo) values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                   pid, agora(), status, it.get("item_id"), it.get("url"), it.get("titulo"), it.get("loja"),
                   it.get("preco"), it.get("avaliacao"), it.get("vendidos"), it.get("prazo"), it.get("envia_eua"),
                   it.get("similaridade"), it.get("classe"), it.get("foto"), it.get("consulta"), it.get("metodo"))
        self.commit()

    # ------------------------------------------------- criativos (fotos)
    def preparar_criativos(self, max_unidades=25, por_unidade=20):
        """Baixa a foto dos criativos distintos das unidades prioritarias e calcula o dHash
        (usado para reconhecer criativos replicados e o mesmo produto em lojas diferentes)."""
        uns = self.q("""select id, page_id, chave from unidades where segmento_ok=1 and ultima_vista > ? and ativos >= 10
                        order by coalesce(ss,0)+coalesce(ds,0)+ativos*0.3 desc limit ?""", agora() - 3 * 86400, max_unidades)
        n = 0
        for u in uns:
            ads = self.q("""select ad_id, imagem, grupo from anuncios where page_id=? and chave=? and imagem!=''
                            and (dhash is null or dhash='') group by grupo order by max(copias) desc limit ?""",
                         u["page_id"], u["chave"], por_unidade)
            for a in ads:
                arq = baixar_imagem(a["imagem"], os.path.join(PASTA_FOTOS, re.sub(r"\D", "", a["ad_id"]) + ".jpg"))
                if arq:
                    self.x("update anuncios set foto_local=?, dhash=? where ad_id=?", arq, dhash(arq), a["ad_id"])
                    n += 1
            self.commit()
        return n

    # ------------------------------------------------- palavras-chave
    def aprender_keywords(self, coleta_id):
        """Mede o rendimento de cada busca da coleta e extrai palavras-chave novas dos anuncios fortes."""
        buscas = self.q("select termo, pais from buscas where coleta_id=? and termo!='*' and (erro is null or erro='')", coleta_id)
        for b in buscas:
            uns = self.q("""select u.produto_id, u.classificacao, u.ds, u.ativos from unidades u join leituras l
                            on l.page_id=u.page_id where l.coleta_id=? and lower(l.keyword)=? and u.segmento_ok=1""",
                         coleta_id, b["termo"].lower())
            drop = sum(1 for u in uns if (u["classificacao"] or "").startswith("DROP"))
            radar = sum(1 for u in uns if u["classificacao"] == "RADAR DE EXPLOSAO")
            ds50 = sum(1 for u in uns if (u["ds"] or 0) >= 50)
            fortes = sum(1 for u in uns if (u["ativos"] or 0) >= 10)
            rend = min(1.0, (3 * drop + 2 * radar + ds50 + 0.3 * fortes) / 6)
            k = self.q1("select relevancia, rendimentos, produtos, n_buscas from keywords where termo=? and pais=?",
                        b["termo"].lower(), b["pais"])
            if not k:
                continue
            hist = (_uj(k["rendimentos"], []) or [])[-19:] + [round(rend, 3)]
            prods = list(dict.fromkeys((_uj(k["produtos"], []) or []) + [u["produto_id"] for u in uns if u["produto_id"]
                                                                          and (u["ativos"] or 0) >= 10]))[-40:]
            rel = (k["relevancia"] or 0) * 0.6 + rend * 0.4 if (k["n_buscas"] or 0) > 1 else rend
            self.x("update keywords set relevancia=?, rendimentos=?, produtos=? where termo=? and pais=?",
                   round(rel, 4), _j(hist), _j(prods), b["termo"].lower(), b["pais"])
        # novas palavras-chave a partir de anuncios com sinais (>= 10 ativos, no segmento)
        novas = 0
        for u in self.q("""select u.id, u.nome, u.subnicho, u.page_id, u.chave from unidades u join leituras l on l.page_id=u.page_id
                           where l.coleta_id=? and u.segmento_ok=1 and u.ativos>=10 group by u.id""", coleta_id):
            txt = " ".join([u["nome"] or ""] + [r["titulo"] + " " + (r["texto"] or "")[:200] for r in self.q(
                "select titulo, texto from anuncios where page_id=? and chave=? limit 8", u["page_id"], u["chave"])])
            for kw in T.extrair_keywords(txt, 5):
                novas += self.adicionar_keyword(kw, "US", "anuncio:" + u["id"], u["subnicho"])
        if novas:
            self.log(f"  Agente: {novas} palavras-chave novas aprendidas dos anuncios")
        self.commit()

    def adicionar_keyword(self, termo, pais="US", origem="", subnicho="", com_espanhol=True):
        termo = re.sub(r"\s+", " ", (termo or "").strip().lower())
        if not termo or len(termo) < 4 or len(termo) > 60:
            return 0
        if T.keyword_proibida(termo):
            return 0
        n = 0
        cur = self.x("insert or ignore into keywords (termo, pais, idioma, origem, subnicho, descoberta) values (?,?,?,?,?,?)",
                     termo, pais, "en", origem, subnicho or T.subnicho(termo), agora())
        n += cur.rowcount
        if com_espanhol:
            es = T.traduzir_es(termo)
            if es:
                cur = self.x("insert or ignore into keywords (termo, pais, idioma, origem, subnicho, descoberta) values (?,?,?,?,?,?)",
                             es, pais, "es", "traducao:" + termo, subnicho or T.subnicho(termo), agora())
                n += cur.rowcount
        return n

    def semear_keywords(self, extras=None):
        """Garante o banco inicial: subnichos (en/es) + lista manual (painel/app)."""
        n = 0
        for sub, termos in T.SUBNICHOS.items():
            for t in termos["en"]:
                n += self.x("insert or ignore into keywords (termo, pais, idioma, origem, subnicho, descoberta) values (?,?,?,?,?,?)",
                            t, "US", "en", "semente:subnicho", sub, agora()).rowcount
            for t in termos["es"]:
                n += self.x("insert or ignore into keywords (termo, pais, idioma, origem, subnicho, descoberta) values (?,?,?,?,?,?)",
                            t, "US", "es", "semente:subnicho", sub, agora()).rowcount
        for termo, pais, dor in extras or []:
            if termo and termo != "*":
                n += self.x("insert or ignore into keywords (termo, pais, idioma, origem, subnicho, descoberta) values (?,?,?,?,?,?)",
                            termo.lower(), pais, T.idioma(termo) if T.idioma(termo) != "?" else "en", "manual:" + (dor or ""),
                            T.subnicho(termo) or dor, agora()).rowcount
        self.commit()
        return n

    def planejar(self, n_buscas=30, n_monitor=40, frac_explorar=0.3, pais="US"):
        """Escolhe as buscas da proxima coleta: 70% as que mais renderam (UCB), 30% exploracao de
        palavras/subnichos ainda pouco pesquisados (radar, anuncios, traducoes). Minimo de 20% em espanhol."""
        ks = [dict(r) for r in self.q("select * from keywords where ativo=1 and pais=?", pais)]
        for k in [k for k in ks if T.keyword_proibida(k["termo"])]:
            self.x("update keywords set ativo=0 where termo=? and pais=?", k["termo"], pais)
            ks.remove(k)
        self.commit()
        recente = agora() - 10 * 3600
        ks = [k for k in ks if not k["ultima_busca"] or k["ultima_busca"] < recente]
        total = sum(k["n_buscas"] or 0 for k in ks) + 1
        buscadas = [k for k in ks if (k["n_buscas"] or 0) > 0]
        nunca = [k for k in ks if not k["n_buscas"]]
        for k in buscadas:
            k["ucb"] = (k["relevancia"] or 0) + 0.35 * math.sqrt(math.log(total) / k["n_buscas"])
        n_exp = max(1, int(round(n_buscas * frac_explorar))) if nunca else 0
        explorar = []
        # exploracao: prioriza radar (mais recente), depois anuncios, depois subnichos menos cobertos
        cob = defaultdict(int)
        for k in buscadas:
            cob[k["subnicho"]] += 1
        prio = {"radar": 0, "anuncio": 1, "traducao": 2, "manual": 3, "semente": 4}
        nunca.sort(key=lambda k: (prio.get((k["origem"] or "").split(":")[0], 5), cob[k["subnicho"]], -(k["descoberta"] or 0)))
        subs_usados = defaultdict(int)
        for k in nunca:
            if len(explorar) >= n_exp:
                break
            if subs_usados[k["subnicho"]] >= max(2, n_exp // 4):
                continue
            explorar.append(k)
            subs_usados[k["subnicho"]] += 1
        explorar += [k for k in nunca if k not in explorar][:n_exp - len(explorar)]
        explotar = sorted(buscadas, key=lambda k: -k["ucb"])[:n_buscas - len(explorar)]
        if len(explotar) < n_buscas - len(explorar):
            explotar += [k for k in nunca if k not in explorar][:n_buscas - len(explorar) - len(explotar)]
        meta_es = int(0.2 * n_buscas)
        n_es = sum(1 for k in explotar + explorar if k["idioma"] == "es")
        if n_es < meta_es:
            extra_es = [k for k in ks if k["idioma"] == "es" and k not in explotar and k not in explorar]
            extra_es.sort(key=lambda k: -(k.get("ucb") or (k["relevancia"] or 0)))
            for k in extra_es[:meta_es - n_es]:
                idx = next((i for i in range(len(explotar) - 1, -1, -1) if explotar[i]["idioma"] != "es"), None)
                if idx is None:
                    break
                explotar[idx] = k
        plano = explotar + explorar
        itens = [(k["termo"], pais, (k["subnicho"] or "Sem subnicho") + (" [explorar]" if k in explorar else ""))
                 for k in plano]
        # monitoramento: anunciantes de produtos com sinais (re-leitura para medir crescimento)
        mon = self.q("""select u.page_id, max(u.anunciante) nome, max(coalesce(u.ss,0)) ss, max(u.ativos) at,
                        max(case when u.classificacao like 'DROP%' then 3 when u.classificacao='RADAR DE EXPLOSAO' then 2
                                 when u.classificacao='HISTORICO INSUFICIENTE' and u.ativos>=10 then 1 else 0 end) pr,
                        max(u.subnicho) sub, max(l.ts) ult, max(l.pais) pais
                        from unidades u left join leituras l on l.page_id=u.page_id
                        where u.segmento_ok=1 and (u.marca_famosa is null or u.marca_famosa='') and u.ativos >= 10
                        group by u.page_id order by pr desc, ss desc, at desc limit ?""", n_monitor)
        monitor = [(m["page_id"], m["nome"], m["pais"] or pais, m["sub"] or "Monitoramento") for m in mon]
        return {"itens": itens, "monitor": monitor,
                "resumo": {"explotar": len(explotar), "explorar": len(explorar), "espanhol": sum(1 for k in plano if k["idioma"] == "es"),
                           "monitor": len(monitor)}}

    # ------------------------------------------------------- auditoria
    def auditar(self, coleta_id=None):
        """Verificacoes automaticas de consistencia (sem rede). A conferencia com a Biblioteca da Meta
        (amostra de 10) e feita pelo minerador durante a coleta e registrada aqui via registrar_auditoria."""
        cid = coleta_id or self.coleta_id
        achados = []
        dup = self.q1("select count(*) n from (select ad_id, count(*) c from anuncios group by ad_id having c>1)")["n"]
        achados.append(("deduplicacao", "anuncios por id", dup == 0, f"{dup} ids duplicados"))
        inc = self.q("select anunciante, motivo from leituras where coleta_id=? and completa=0", cid)
        achados.append(("coleta", "leituras incompletas", True,
                        f"{len(inc)} leituras incompletas (excluidas de comparacoes de crescimento)"))
        semlink = self.q1("select count(*) n from unidades where segmento_ok=1 and (link_loja is null or link_loja='') and ultima_vista>?",
                          agora() - 86400)["n"]
        achados.append(("dados ausentes", "unidades sem link de loja", True, f"{semlink} produtos sem link de loja (24h)"))
        # consistencia: novos(7d) nunca maior que ativos
        bad = self.q1("select count(*) n from snaps where novos_7 > ativos")["n"]
        achados.append(("consistencia", "novos <= ativos", bad == 0, f"{bad} snapshots inconsistentes"))
        crit = self.q("""select id, anunciante, nome, ss_provisorio from unidades where classificacao in
                         ('DROP ESCALANDO','DROP EXPLODINDO') and ss_provisorio=1""")
        achados.append(("regras", "DROP so com historico", len(crit) == 0, f"{len(crit)} violacoes"))
        for tipo, item, ok, det in achados:
            self.registrar_auditoria(tipo, item, ok, det, cid)
        return achados

    def registrar_auditoria(self, tipo, item, ok, detalhe, coleta_id=None):
        self.x("insert into auditoria (ts, coleta_id, tipo, item, ok, detalhe) values (?,?,?,?,?,?)",
               agora(), coleta_id or self.coleta_id, tipo, item, 1 if ok else 0, str(detalhe)[:800])
        self.commit()

    def amostra_auditoria(self, n=10):
        """As n unidades do topo (para conferir direto na Biblioteca da Meta)."""
        return [dict(r) for r in self.q("""select u.id, u.page_id, u.anunciante, u.chave, u.ativos, u.nome,
                (select ad_id from anuncios a where a.page_id=u.page_id and a.chave=u.chave order by copias desc limit 1) ad_id
                from unidades u where u.segmento_ok=1 and (u.marca_famosa is null or u.marca_famosa='')
                and u.ultima_vista > ? order by
                case when u.classificacao like 'DROP%' then 0 when u.classificacao='RADAR DE EXPLOSAO' then 1 else 2 end,
                coalesce(u.ss,0) desc, u.ativos desc limit ?""", agora() - 86400, n)]


# ---------------------------------------------------------------------------
# Importacao do historico REAL ja minerado (planilhas e JSON brutos do PC)
# ---------------------------------------------------------------------------
def _ts_de_nome(nome, padrao):
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})_(\d{2})(\d{2})", nome)
    if m:
        return time.mktime(datetime(*map(int, m.groups())).timetuple())
    return padrao


def _digital(ids):
    return hashlib.sha1(",".join(sorted(ids)).encode()).hexdigest()


def ja_importada(ag, digital):
    """Rodadas refeitas com --refazer geram planilhas novas com os MESMOS anuncios: nao sao coletas novas."""
    return ag.q1("select id from coletas where json_extract(plano, '$.digital')=?", digital) is not None


def importar_json(ag, caminho, ts=None):
    """Importa um .json salvo pelo minerador (--json): dados por anuncio, com total informado pela Meta."""
    d = json.load(open(caminho, encoding="utf-8"))
    ts = ts or os.path.getmtime(caminho)
    dig = _digital([a["id"] for info in d["anunciantes"].values() for a in info["ads"]])
    if ja_importada(ag, dig):
        return None
    ag.iniciar_coleta("importacao-json", {"arquivo": os.path.basename(caminho), "digital": dig}, ts=ts, fonte="historico")
    resumo = d.get("resumo_kw", [])
    for r in resumo:
        kw, pais, tot = r[0], r[1], r[-1]
        ag.registrar_busca(kw, pais, tot, 0, 0, 0, ts=ts)
    for pid, info in d["anunciantes"].items():
        ads = []
        for a in info["ads"]:
            ads.append({**a, "inicio": a.get("inicio"), "ativo": a.get("ativo", True)})
        ag.registrar_leitura(pid, info.get("nome", ""), info.get("pais", "US"), info.get("total") or 0, ads,
                             {"origem": "historico-json", "parou_natural": False}, ts=ts,
                             keyword=info.get("keyword", ""), dor=info.get("dor", ""))
    ag.finalizar_coleta({"importado": caminho})
    return ag.coleta_id


def importar_xlsx(ag, caminho, ts=None):
    """Importa uma planilha meta_ads_*.xlsx (abas Anunciantes + Anuncios, com links da Biblioteca)."""
    from openpyxl import load_workbook
    from urllib.parse import urlparse, parse_qs
    wb = load_workbook(caminho, read_only=False)
    if "Anuncios" not in wb.sheetnames or "Anunciantes" not in wb.sheetnames:
        return None
    ts = ts or _ts_de_nome(os.path.basename(caminho), os.path.getmtime(caminho))
    sh = wb["Anunciantes"]
    cab = [c.value for c in sh[1]]
    i_nome = cab.index("Anunciante")
    i_tot = next(i for i, c in enumerate(cab) if c and str(c).startswith("Total anuncios"))
    i_kw = cab.index("Palavra-chave") if "Palavra-chave" in cab else None
    i_dor = cab.index("Dor") if "Dor" in cab else None
    i_link = len(cab) - 1
    anun = {}
    for row in sh.iter_rows(min_row=2):
        nome = row[i_nome].value
        lk = row[i_link].hyperlink.target if row[i_link].hyperlink else ""
        pid = (parse_qs(urlparse(lk).query).get("view_all_page_id") or [""])[0]
        pais = (parse_qs(urlparse(lk).query).get("country") or ["US"])[0]
        if nome and pid:
            anun[nome] = {"pid": pid, "total": row[i_tot].value or 0, "pais": pais, "ads": [],
                          "kw": row[i_kw].value if i_kw is not None else "", "dor": row[i_dor].value if i_dor is not None else ""}
    sh = wb["Anuncios"]
    cab = [c.value for c in sh[1]]
    ix = {n: cab.index(n) for n in cab if n}
    import minerador_meta_ads as M
    for row in sh.iter_rows(min_row=2):
        nome = row[ix["Anunciante"]].value
        if nome not in anun:
            continue
        lk_ad = row[ix["Ver anuncio"]].hyperlink.target if row[ix["Ver anuncio"]].hyperlink else ""
        ad_id = (parse_qs(urlparse(lk_ad).query).get("id") or [""])[0]
        if not ad_id:
            continue
        loja = row[ix["Link da loja"]].hyperlink.target if row[ix["Link da loja"]].hyperlink else ""
        titulo = row[ix["Produto"]].value or ""
        ini = row[ix["Inicio"]].value
        anun[nome]["ads"].append({"id": ad_id, "grupo": ad_id, "copias": row[ix["Copias do criativo"]].value or 1,
                                  "inicio": str(ini)[:10] if ini else None, "ativo": True, "link_loja": loja,
                                  "dominio": M.dominio_de(loja), "titulo": titulo, "texto": "",
                                  "produto": M.chave_produto(loja, titulo), "imagem": ""})
    dig = _digital([a["id"] for x in anun.values() for a in x["ads"]])
    if not dig or ja_importada(ag, dig):
        return None
    ag.iniciar_coleta("importacao-xlsx", {"arquivo": os.path.basename(caminho), "digital": dig}, ts=ts, fonte="historico")
    for nome, a in anun.items():
        ag.registrar_leitura(a["pid"], nome, a["pais"], a["total"], a["ads"], {"origem": "historico-xlsx"}, ts=ts,
                             keyword=a["kw"] or "", dor=a["dor"] or "")
    ag.finalizar_coleta({"importado": caminho})
    return ag.coleta_id
