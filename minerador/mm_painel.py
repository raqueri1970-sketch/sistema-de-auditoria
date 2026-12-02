# -*- coding: utf-8 -*-
"""Monta os dados de INTELIGENCIA do painel HTML a partir da memoria do agente (minerador_inteligencia.db)."""
import json
import os
import time
from collections import defaultdict
from datetime import datetime

import mm_texto as T
import mm_loja as L

LIB_AD = "https://www.facebook.com/ads/library/?id={}"
LIB_PAGE = ("https://www.facebook.com/ads/library/?active_status=active&ad_type=all&country={}"
            "&view_all_page_id={}&search_type=page&media_type=all")


def _uj(s, p=None):
    try:
        return json.loads(s) if s else p
    except Exception:
        return p


def _data(ts):
    return datetime.fromtimestamp(ts).strftime("%d/%m/%Y %H:%M") if ts else ""


def _foto(pasta, a):
    fl = a.get("foto_local") or ""
    if fl and os.path.exists(fl):
        return "fotos_meta/" + os.path.basename(fl)
    arq = os.path.join(pasta, "fotos_meta", "".join(c for c in str(a.get("ad_id", "")) if c.isdigit()) + ".jpg")
    if os.path.exists(arq):
        return "fotos_meta/" + os.path.basename(arq)
    return a.get("imagem") or ""


def dados(ag, pasta, max_unidades=700):
    t0 = time.time()
    lim = time.time() - 30 * 86400
    prod_info = ag._info_produtos()
    uns = [dict(r) for r in ag.q(
        """select * from unidades where segmento_ok=1 and ultima_vista > ? and (ativos >= 5 or classificacao in
           ('RADAR DE EXPLOSAO','DROP EXPLODINDO','DROP ESCALANDO','SINAIS DE SATURACAO','DESACELERANDO','DROP DESACELERANDO'))
           order by case when classificacao like 'DROP%' then 0 when classificacao='RADAR DE EXPLOSAO' then 1 else 2 end,
           coalesce(ss,0) desc, ativos desc limit ?""", lim, max_unidades)]
    leitura_pais = {r["page_id"]: r["pais"] for r in ag.q("select page_id, max(pais) pais from leituras group by page_id")}
    out_un = []
    for u in uns:
        d = _uj(u["dados"], {}) or {}
        ds, ss = d.get("ds") or {}, d.get("ss") or {}
        pi = prod_info.get(u["produto_id"], {})
        loja = ag.loja(u["dominio"])
        ads = [dict(r) for r in ag.q(
            """select a.*, (select count(distinct u2.dominio) from anuncios a2 join unidades u2 on u2.page_id=a2.page_id
                  and u2.chave=a2.chave where a2.dhash=a.dhash and a.dhash!='' and u2.dominio!=?) outras_lojas
               from anuncios a where a.page_id=? and a.chave=? group by a.grupo order by a.ultima_vista desc, a.copias desc limit 20""",
            u["dominio"] or "", u["page_id"], u["chave"])]
        ultima = max((a["ultima_vista"] or 0) for a in ads) if ads else 0
        criativos = []
        for a in ads:
            txt = (a["texto"] or "") + " " + (a["titulo"] or "")
            criativos.append({
                "id": a["ad_id"], "link": LIB_AD.format(a["ad_id"]), "img": _foto(pasta, a), "video": a["video"] or "",
                "inicio": a["inicio"] or "", "ativo": (a["ultima_vista"] or 0) >= ultima - 60,
                "copias": a["copias"], "gancho": T.gancho(a["titulo"], a["texto"]), "dor": ", ".join(T.dores(txt)[:2]),
                "argumento": ", ".join(T.argumentos(txt)[:3]), "formato": a["formato"] or ("video" if a["video"] else "imagem"),
                "idioma": a["idioma"] or "?", "replicado": a.get("outras_lojas") or 0})
        forn = [dict(r) for r in ag.q("select * from fornecedores where produto_id=? order by similaridade desc limit 3",
                                      u["produto_id"])]
        fb = ag.q1("select status, ts, detalhe from forn_buscas where produto_id=?", u["produto_id"])
        serie = [[round(s["ts"]), s["ativos"], s["comparavel"]] for s in ag.serie(u["id"], False)][-40:]
        prod = ag.q1("select * from produtos where id=?", u["produto_id"]) if u["produto_id"] else None
        mov = ss.get("movimento") or {}
        tecs = [x.strip() for x in (u["tecnologia"] or "").split(",") if x.strip()]
        ref_ad = ads[0]["ad_id"] if ads else ""
        out_un.append({
            "id": u["id"], "produto_id": u["produto_id"], "nome": loja.get("produto_titulo") or u["nome"],
            "foto": next((c["img"] for c in criativos if c["img"]), "") or loja.get("imagem_produto", ""),
            "subnicho": u["subnicho"] or "", "tecnologia": u["tecnologia"] or "", "anunciante": u["anunciante"],
            "dominio": u["dominio"], "link_loja": u["link_loja"], "plataforma": loja.get("plataforma", ""),
            "n_produtos_loja": loja.get("n_produtos"), "prazo": (f"{loja['prazo_min']}-{loja['prazo_max']} dias"
                                                                  if loja.get("prazo_max") else ""),
            "n_lojas": len(pi.get("dominios", set()) - {"(sem site)"}), "n_anunciantes": len(pi.get("paginas", set())),
            "ativos": u["ativos"], "novos": mov.get("novos") if mov else None, "desativados": mov.get("desativados") if mov else None,
            "iniciados": ss.get("iniciados") or {}, "janelas": ss.get("janelas") or {},
            "criativos_unicos": len({a["grupo"] for a in ads}) if len(ads) < 20 else
            (ag.q1("select count(distinct grupo) n from anuncios where page_id=? and chave=? and ultima_vista>=?",
                   u["page_id"], u["chave"], ultima - 60)["n"]),
            "serie": serie, "ds": u["ds"], "ds_cob": u["ds_cobertura"], "ds_classe": ds.get("classe", ""),
            "ds_ev": ds.get("evidencias", []), "ds_comp": ds.get("componentes", {}),
            "ss": u["ss"], "ss_cob": u["ss_cobertura"], "ss_prov": bool(u["ss_provisorio"]), "ss_ev": ss.get("evidencias", []),
            "ss_comp": ss.get("componentes", {}), "classificacao": u["classificacao"], "tendencia": u["tendencia"],
            "confianca": u["confianca"], "primeiro_anuncio": (prod["primeiro_anuncio"] if prod else "") or "",
            "primeira_vista": _data(u["primeira_vista"]),
            "lancamento": loja.get("produto_publicado", ""),
            "lancamento_fonte": "publicacao do produto na loja (Shopify)" if loja.get("produto_publicado") else "",
            "link_anuncio": LIB_AD.format(ref_ad) if ref_ad else "",
            "link_anunciante": LIB_PAGE.format(leitura_pais.get(u["page_id"], "US"), u["page_id"]),
            "criativos": criativos, "fornecedores": forn,
            "forn_status": fb["status"] if fb else "", "forn_quando": _data(fb["ts"]) if fb else "",
            "forn_detalhe": fb["detalhe"] if fb else "", "regulatorio": T.nota_regulatoria(tecs, " ".join(c["gancho"] for c in criativos)),
            "atualizado": _data(u["ultima_vista"]),
        })
    # concorrencia por produto
    conc = []
    por_prod = defaultdict(list)
    for x in out_un:
        if x["produto_id"]:
            por_prod[x["produto_id"]].append(x)
    for pid, xs in por_prod.items():
        pi = prod_info.get(pid, {})
        idiomas = sorted({c["idioma"] for x in xs for c in x["criativos"] if c["idioma"] in ("en", "es")})
        conc.append({"produto_id": pid, "nome": max(xs, key=lambda x: x["ativos"])["nome"], "foto": xs[0]["foto"],
                     "subnicho": xs[0]["subnicho"], "lojas": sorted(pi.get("dominios", set()) - {"(sem site)"}),
                     "n_anunciantes": len(pi.get("paginas", set())), "novos_anunciantes_7d": pi.get("novos_anunciantes_7d", 0),
                     "criativos_replicados": pi.get("criativos_replicados", 0), "idiomas": idiomas,
                     "ativos_total": sum(x["ativos"] for x in xs),
                     "unidades": [{"id": x["id"], "anunciante": x["anunciante"], "dominio": x["dominio"], "ativos": x["ativos"],
                                   "classificacao": x["classificacao"]} for x in sorted(xs, key=lambda x: -x["ativos"])]})
    conc.sort(key=lambda c: (-len(c["lojas"]), -c["n_anunciantes"], -c["ativos_total"]))
    radar = [dict(r) for r in ag.q(
        """select i.*, f.nome fonte, f.regiao, f.categoria from radar_itens i join radar_fontes f on f.id=i.fonte_id
           where i.keywords != '[]' order by coalesce(nullif(i.lancamento,''),'0000') desc, i.primeira_vista desc limit 400""")]
    for r in radar:
        r["keywords"] = _uj(r["keywords"], [])
        r["primeira_vista"] = _data(r["primeira_vista"])
    fontes = [dict(r) for r in ag.q("select id, nome, url, modo, regiao, categoria, status, confiavel, n_itens_ult, ultima_verif, auto from radar_fontes order by auto, regiao, nome")]
    for f in fontes:
        f["ultima_verif"] = _data(f["ultima_verif"])
    kws = [dict(r) for r in ag.q(
        """select termo, pais, idioma, origem, subnicho, descoberta, n_buscas, ultima_busca, anunciantes_ult, anuncios_meta_ult,
           produtos, relevancia, rendimentos from keywords order by relevancia desc, n_buscas desc, descoberta desc limit 900""")]
    for k in kws:
        k["descoberta"] = _data(k["descoberta"])
        k["ultima_busca"] = _data(k["ultima_busca"])
        k["produtos"] = len(_uj(k["produtos"], []) or [])
        k["rendimentos"] = _uj(k["rendimentos"], [])
    coletas = [dict(r) for r in ag.q("select * from coletas order by inicio desc limit 80")]
    for c in coletas:
        c["inicio"], c["fim"] = _data(c["inicio"]), _data(c["fim"])
        c["resumo"] = _uj(c["resumo"], {})
        c["plano"] = {k: v for k, v in (_uj(c["plano"], {}) or {}).items() if k != "digital"}
    ult = ag.q1("select id from coletas where fonte='robo' order by inicio desc limit 1") or \
        ag.q1("select id from coletas order by inicio desc limit 1")
    ua = ag.q1("select max(coleta_id) c from auditoria")
    audit = [dict(r) for r in ag.q("select * from auditoria where coleta_id=? order by id", ua["c"])] if ua and ua["c"] else []
    for a in audit:
        a["ts"] = _data(a["ts"])
    eventos = [dict(r) for r in ag.q("select * from eventos order by ts desc limit 120")]
    for e in eventos:
        e["ts"] = _data(e["ts"])
    leit = ag.q1("""select count(*) n, sum(completa) c from leituras where coleta_id=?""", ult["id"]) if ult else None
    prioridade = [x["id"] for x in out_un if x["classificacao"] in ("DROP EXPLODINDO", "DROP ESCALANDO")][:5]
    if len(prioridade) < 5:
        prioridade += [x["id"] for x in out_un if x["classificacao"] == "RADAR DE EXPLOSAO" and x["id"] not in prioridade][:5 - len(prioridade)]
    return {
        "gerado_em": datetime.now().strftime("%d/%m/%Y %H:%M"), "unidades": out_un, "concorrencia": conc[:300],
        "radar": radar, "fontes": fontes, "keywords": kws, "coletas": coletas, "auditoria": audit, "eventos": eventos,
        "prioridade": prioridade,
        "resumo": {"anuncios": ag.q1("select count(*) n from anuncios")["n"],
                   "produtos": ag.q1("select count(*) n from produtos")["n"],
                   "coletas": ag.q1("select count(*) n from coletas")["n"],
                   "keywords": ag.q1("select count(*) n from keywords")["n"],
                   "fornecedores": ag.q1("select count(*) n from fornecedores")["n"],
                   "leituras_ult": leit["n"] if leit else 0, "completas_ult": leit["c"] if leit else 0,
                   "radar_ultimo": _data(ag.cfg("radar_ultimo", 0) or 0), "tempo": round(time.time() - t0, 1)},
    }
