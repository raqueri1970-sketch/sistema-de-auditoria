# -*- coding: utf-8 -*-
"""
RADAR INTERNACIONAL DE NOVIDADES (mineracao profunda a cada 48 h).

Fontes (verificadas a cada execucao; so entram no automatico se responderem de forma consistente):
  shopify  -> catalogo publico /products.json (traz a DATA DE PUBLICACAO real do produto na loja)
  rss      -> feeds de noticias (Health Chosun, Google Noticias em ingles/coreano/espanhol, feiras)
  html     -> paginas de lancamentos/feiras (JSON-LD, __NEXT_DATA__, og:)
  auto     -> lojas Shopify de anunciantes com sinais de dropshipping (descobertas pelo proprio robo)

Cada novidade vira palavras-chave (ingles + espanhol) no banco do agente, origem 'radar:<fonte>'.
Grandes marcas sao referencia de INOVACAO (nao produto para revenda).
"""
import hashlib
import json
import re
import time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from urllib.parse import quote, urlparse

import mm_loja as L
import mm_texto as T

GN = "https://news.google.com/rss/search?q={q}&hl={hl}&gl={gl}&ceid={gl}:{lang}"


def _gn(q, hl="en-US", gl="US", lang="en"):
    return GN.format(q=quote(q), hl=hl, gl=gl, lang=lang)


# id, nome, url, modo, regiao, categoria
FONTES_PADRAO = [
    # Coreia
    ("hwahae", "Hwahae (rankings)", "https://www.hwahae.co.kr/rankings", "html", "Coreia", "skincare"),
    ("oliveyoung_kr", "Olive Young Coreia", "https://www.oliveyoung.co.kr/store/main/getBestList.do", "html", "Coreia", "skincare"),
    ("health_chosun", "Health Chosun", "https://health.chosun.com/site/data/rss/rss.xml", "rss", "Coreia", "saude"),
    ("gn_kr_device", "Noticias KR: dispositivos de beleza", _gn("신제품 뷰티디바이스", "ko", "KR", "ko"), "rss", "Coreia", "estetica"),
    ("gn_kr_skincare", "Noticias KR: lancamentos skincare", _gn("신제품 출시 앰플 PDRN 펩타이드", "ko", "KR", "ko"), "rss", "Coreia", "skincare"),
    ("gn_kr_health", "Noticias KR: aparelhos de saude", _gn("홈케어 의료기기 신제품 통증", "ko", "KR", "ko"), "rss", "Coreia", "fisioterapia"),
    ("gn_kbeauty", "K-Beauty (Korean Beauty Now/Seoul Beauty Report/K-Beauty TMI)", _gn("K-beauty new launch"), "rss", "Coreia", "skincare"),
    ("medicube", "Medicube", "https://medicube.us", "shopify", "Coreia", "estetica"),
    ("cosrx", "COSRX", "https://www.cosrx.com", "shopify", "Coreia", "skincare"),
    ("boj", "Beauty of Joseon", "https://beautyofjoseon.com", "shopify", "Coreia", "skincare"),
    ("skin1004", "SKIN1004", "https://skin1004.com", "shopify", "Coreia", "skincare"),
    ("anua", "Anua", "https://anua.us", "shopify", "Coreia", "skincare"),
    ("torriden", "Torriden", "https://torriden.us", "shopify", "Coreia", "skincare"),
    ("vt", "VT Cosmetics", "https://vtcosmetics.us", "shopify", "Coreia", "skincare"),
    # Cosmeticos e beleza (EUA/Europa)
    ("sokoglam", "Soko Glam", "https://sokoglam.com", "shopify", "EUA", "skincare"),
    ("ulta_new", "Ulta Beauty - novidades", "https://www.ulta.com/shop/new-beauty-products", "html", "EUA", "skincare"),
    ("sephora_new", "Sephora - novidades", "https://www.sephora.com/beauty/new-beauty-products", "html", "EUA", "skincare"),
    ("currentbody", "CurrentBody", "https://www.currentbody.com", "shopify", "Europa", "estetica"),
    ("foreo", "FOREO", "https://www.foreo.com/new", "html", "Europa", "estetica"),
    ("solawave", "Solawave", "https://solawave.co", "shopify", "EUA", "estetica"),
    ("jovs", "JOVS", "https://jovs.com", "shopify", "Asia", "estetica"),
    ("ulike", "Ulike", "https://ulike.com", "shopify", "Asia", "estetica"),
    # Dores, ortopedia e tecnologias corporais
    ("therabody", "Therabody", "https://www.therabody.com", "shopify", "EUA", "fisioterapia"),
    ("hyperice", "Hyperice", "https://hyperice.com", "shopify", "EUA", "fisioterapia"),
    ("comfytemp", "Comfytemp", "https://comfytemp.com", "shopify", "EUA", "ortopedia"),
    ("vivehealth", "Vive Health", "https://vivehealth.com", "shopify", "EUA", "ortopedia"),
    ("homedics", "HoMedics", "https://www.homedics.com", "shopify", "EUA", "fisioterapia"),
    ("sharperimage", "Sharper Image", "https://www.sharperimage.com", "shopify", "EUA", "fisioterapia"),
    ("renpho", "RENPHO", "https://www.renpho.com", "shopify", "EUA", "fisioterapia"),
    # Feiras e inovacao
    ("medica", "MEDICA (noticias)", _gn("MEDICA Dusseldorf new device home care"), "rss", "Europa", "feiras"),
    ("rehacare", "REHACARE (noticias)", _gn("REHACARE new product rehabilitation"), "rss", "Europa", "feiras"),
    ("ces", "CES (saude e beleza)", _gn("CES health beauty wellness device unveiled"), "rss", "EUA", "feiras"),
    ("cosmoprof", "Cosmoprof (noticias)", _gn("Cosmoprof new beauty device launch"), "rss", "Europa", "feiras"),
    # Lancamentos e necessidades emergentes (EUA, inclusive publico hispanico)
    ("gn_pain_tech", "Noticias EUA: tecnologia contra dor", _gn("new at-home pain relief device launch"), "rss", "EUA", "fisioterapia"),
    ("gn_beauty_device", "Noticias EUA: aparelhos de beleza", _gn("new at-home beauty device launch"), "rss", "EUA", "estetica"),
    ("gn_skin_ingredient", "Noticias: ingredientes novos", _gn("new skincare ingredient trend PDRN exosome peptide"), "rss", "Global", "skincare"),
    ("gn_hair", "Noticias: tecnologia capilar", _gn("hair loss new device launch at home"), "rss", "Global", "capilar"),
    ("gn_sleep", "Noticias: sono e ronco", _gn("new snoring sleep device launch"), "rss", "Global", "sono"),
    ("gn_feet", "Noticias: pes e podologia", _gn("new foot pain neuropathy device launch"), "rss", "Global", "podologia"),
    ("gn_es", "Noticias ES: novedades belleza y salud", _gn("nuevo dispositivo belleza salud lanzamiento", "es-419", "US", "es"), "rss", "EUA (hispanico)", "geral"),
    ("prn_health", "PR Newswire - Health", "https://www.prnewswire.com/rss/health-latest-news/health-latest-news-list.rss", "rss", "EUA", "geral"),
]

KO_EN = {
    "앰플": "ampoule", "세럼": "serum", "패치": "patch", "마스크": "mask", "디바이스": "device", "괄사": "gua sha",
    "레드라이트": "red light", "탈모": "hair loss", "두피": "scalp", "콜라겐": "collagen", "펩타이드": "peptide",
    "엑소좀": "exosome", "마사지기": "massager", "리프팅": "lifting", "미세침": "microneedle", "마이크로니들": "microneedle",
    "여드름": "acne", "기미": "dark spots", "주름": "wrinkles", "모공": "pores", "무릎": "knee", "허리": "back",
    "목": "neck", "발": "foot", "수면": "sleep", "코골이": "snoring", "이갈이": "teeth grinding", "미백": "whitening",
    "전동칫솔": "electric toothbrush", "고주파": "radiofrequency", "초음파": "ultrasonic", "갈바닉": "galvanic",
    "미세전류": "microcurrent", "LED": "led", "연어": "salmon dna", "PDRN": "pdrn", "흉터": "scar", "튼살": "stretch marks",
    "셀룰라이트": "cellulite", "이중턱": "double chin", "다크서클": "dark circles", "찜질기": "heating pad",
    "저주파": "tens", "공기압": "air compression", "종아리": "calf", "어깨": "shoulder", "손목": "wrist",
}


def _id(*p):
    return hashlib.sha1("|".join(p).encode()).hexdigest()[:16]


def _data_iso(s):
    if not s:
        return ""
    try:
        return parsedate_to_datetime(s).date().isoformat()
    except Exception:
        m = re.search(r"\d{4}-\d{2}-\d{2}", s)
        return m.group(0) if m else ""


def ler_rss(xml):
    itens = []
    for bloco in re.findall(r"<item[ >].*?</item>|<entry[ >].*?</entry>", xml, re.S):
        def tag(n):
            m = re.search(r"<%s[^>]*>(.*?)</%s>" % (n, n), bloco, re.S)
            return unescape(re.sub(r"<!\[CDATA\[|\]\]>", "", m.group(1))).strip() if m else ""
        link = tag("link") or (re.search(r'<link[^>]+href="([^"]+)"', bloco) or [None, ""])[1]
        tit = re.sub(r"<[^>]+>", "", tag("title"))
        desc = re.sub(r"<[^>]+>", " ", tag("description") or tag("summary"))[:500]
        img = (re.search(r'<(?:media:content|enclosure)[^>]+url="([^"]+)"', bloco) or [None, ""])[1]
        data = _data_iso(tag("pubDate") or tag("published") or tag("updated"))
        if tit:
            itens.append({"titulo": tit[:220], "url": link, "descricao": desc, "imagem": img, "data": data,
                          "fonte_data": "data de publicacao da noticia"})
    return itens


def ler_shopify(raiz, limite=60, info=None):
    st, js, erro = L.baixar(raiz.rstrip("/") + f"/products.json?limit={limite}", aceitar="application/json")
    if info is not None:
        info.update({"status": st, "erro": "" if st else erro})
    try:
        prods = json.loads(js).get("products", []) if js else []
    except Exception:
        prods = []
    itens = []
    for p in prods:
        pub = (p.get("published_at") or p.get("created_at") or "")[:10]
        itens.append({"titulo": p.get("title", "")[:220], "url": raiz.rstrip("/") + "/products/" + p.get("handle", ""),
                      "descricao": (p.get("product_type") or "") + " " + " ".join(p.get("tags") or [])[:200] + " " +
                      re.sub(r"<[^>]+>", " ", p.get("body_html") or "")[:300],
                      "imagem": (p.get("images") or [{}])[0].get("src", ""), "data": pub,
                      "fonte_data": "data de publicacao do produto na loja (Shopify)",
                      "preco": min([v.get("price") for v in p.get("variants", []) if v.get("price")] or [""]),
                      "marca": p.get("vendor", "")})
    return itens


def _objetos(o, out, prof=0):
    if prof > 12 or len(out) > 200:
        return
    if isinstance(o, dict):
        nome = o.get("name") or o.get("productName") or o.get("title")
        if isinstance(nome, str) and 6 <= len(nome) <= 160 and any(k in o for k in ("brand", "price", "image", "imageUrl",
                                                                                     "brandName", "salePrice", "productId")):
            img = o.get("image") or o.get("imageUrl") or ""
            if isinstance(img, list):
                img = img[0] if img else ""
            if isinstance(img, dict):
                img = img.get("url", "")
            brand = o.get("brand") or o.get("brandName") or ""
            if isinstance(brand, dict):
                brand = brand.get("name", "")
            out.append({"titulo": nome, "imagem": img if isinstance(img, str) else "", "marca": str(brand)[:60],
                        "url": o.get("url") or "", "descricao": str(o.get("description") or "")[:300]})
        for v in o.values():
            _objetos(v, out, prof + 1)
    elif isinstance(o, list):
        for v in o:
            _objetos(v, out, prof + 1)


def ler_html(html, url):
    out = []
    for bloco in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', html, re.S):
        try:
            _objetos(json.loads(bloco), out)
        except Exception:
            pass
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if m:
        try:
            _objetos(json.loads(m.group(1)), out)
        except Exception:
            pass
    vistos, itens = set(), []
    for o in out:
        k = o["titulo"].lower()
        if k in vistos:
            continue
        vistos.add(k)
        u = o["url"]
        if u and u.startswith("/"):
            p = urlparse(url)
            u = f"{p.scheme}://{p.netloc}{u}"
        itens.append({**o, "url": u or url, "data": "", "fonte_data": "data de lancamento nao informada pela fonte"})
    return itens[:120]


def keywords_do_item(it, fonte_nome=""):
    txt = " ".join([it.get("titulo", ""), it.get("descricao", "")])
    # nomes de marca/loja nunca viram palavra-chave (sao referencia, nao produto para revenda)
    for marca in filter(None, [it.get("marca", ""), fonte_nome.split(" (")[0].split(":")[-1].strip()]):
        txt = re.sub(re.escape(marca), " ", txt, flags=re.I)
    if T._ACESSORIO.search(it.get("titulo", "")):
        return []
    kws = T.extrair_keywords(txt, 4)
    # coreano -> ingles (glossario)
    if re.search(r"[가-힣]", txt):
        en = [v for k, v in KO_EN.items() if k in txt]
        tecs = [v for v in en if v in ("led", "red light", "radiofrequency", "ultrasonic", "galvanic", "microcurrent",
                                       "pdrn", "salmon dna", "collagen", "peptide", "exosome", "microneedle", "tens", "air compression")]
        nucleos = [v for v in en if v in ("ampoule", "serum", "patch", "mask", "device", "massager", "heating pad",
                                          "electric toothbrush", "gua sha")]
        alvos = [v for v in en if v not in tecs and v not in nucleos]
        for t in tecs[:2]:
            for n in nucleos[:2] or ["device"]:
                kws.append(f"{t} {n}")
        for a in alvos[:2]:
            for n in nucleos[:1]:
                kws.append(f"{a} {n}")
    return list(dict.fromkeys(k for k in kws if 2 <= len(k.split()) <= 4))[:3]


def executar(ag, log=print, max_itens_fonte=60, forcar=False):
    """Mineracao profunda do radar. Respeita o intervalo de 48 h (a menos que forcar=True)."""
    ult = ag.cfg("radar_ultimo", 0) or 0
    if not forcar and time.time() - ult < 47 * 3600:
        log(f"Radar de Novidades: ultima execucao ha {(time.time() - ult) / 3600:.1f} h (intervalo 48 h) - pulando")
        return None
    for fid, nome, url, modo, reg, cat in FONTES_PADRAO:
        ag.x("insert or ignore into radar_fontes (id, nome, url, tipo, regiao, categoria, modo) values (?,?,?,?,?,?,?)",
             fid, nome, url, "referencia", reg, cat, modo)
    descobrir_fontes(ag, log)
    ag.commit()
    fontes = [dict(r) for r in ag.q("select * from radar_fontes where ativo=1")]
    tot_novos, tot_kw = 0, 0
    log(f"RADAR DE NOVIDADES: {len(fontes)} fontes")
    for f in fontes:
        t0 = time.time()
        try:
            if f["modo"] == "shopify":
                inf = {}
                itens = ler_shopify(f["url"], max_itens_fonte, inf)
                st = inf.get("status") or 0
            else:
                st, txt, _ = L.baixar(f["url"], timeout=25)
                itens = ler_rss(txt) if f["modo"] == "rss" else ler_html(txt, f["url"]) if txt else []
        except Exception as e:
            st, itens = 0, []
            ag.evento("erro", "radar", f"{f['nome']}: {e}")
        ver = (json.loads(f["verificacoes"] or "[]") + [{"ts": int(time.time()), "status": st, "itens": len(itens)}])[-6:]
        ok_recent = sum(1 for v in ver[-3:] if v["itens"] >= 3)
        confiavel = 1 if ok_recent >= 2 or (len(ver) == 1 and len(itens) >= 3) else 0
        situacao = "ok" if itens else (f"bloqueada (HTTP {st})" if st in (401, 403, 429) else
                                       f"sem itens legiveis (HTTP {st})" if st else "nao respondeu")
        ag.x("update radar_fontes set status=?, verificacoes=?, confiavel=?, n_itens_ult=?, ultima_verif=? where id=?",
             situacao, json.dumps(ver), confiavel, len(itens), time.time(), f["id"])
        novos = 0
        for it in itens[:max_itens_fonte]:
            iid = _id(f["id"], it.get("url") or it["titulo"])
            if ag.q1("select 1 from radar_itens where id=?", iid):
                continue
            txt = it["titulo"] + " " + it.get("descricao", "")
            sub = T.subnicho(txt)
            tecs = T.tecnologias(txt)
            if not sub and not tecs and f["categoria"] not in ("skincare", "estetica", "fisioterapia", "ortopedia"):
                continue  # noticia fora de saude/beleza
            ok_seg, _ = T.filtrar_segmento(it["titulo"], it.get("descricao", ""), "", "")
            # catalogo antigo (> 6 meses) nao e novidade: registra, mas so gera palavra-chave se houver tecnologia
            antigo = bool(it.get("data")) and it["data"] < (datetime.now() - timedelta(days=183)).date().isoformat()
            kws = keywords_do_item(it, f["nome"]) if ok_seg and (not antigo or tecs) else []
            difs = ", ".join(T.argumentos(txt)[:3] + tecs[:3])
            ag.x("""insert into radar_itens (id, fonte_id, titulo, url, imagem, preco, lancamento, fonte_data, primeira_vista,
                    subnicho, tecnologia, diferenciais, keywords, marca) values (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                 iid, f["id"], it["titulo"], it.get("url", ""), it.get("imagem", ""), str(it.get("preco", "")),
                 it.get("data", ""), it.get("fonte_data", ""), time.time(), sub, ", ".join(tecs), difs,
                 json.dumps(kws, ensure_ascii=False), it.get("marca", ""))
            for k in kws:
                tot_kw += ag.adicionar_keyword(k, "US", "radar:" + f["id"], sub)
            novos += 1
        tot_novos += novos
        ag.commit()
        log(f"  {f['nome']}: {situacao}, {len(itens)} itens lidos, {novos} novidades ({time.time() - t0:.0f}s)")
    ag.set_cfg("radar_ultimo", time.time())
    log(f"Radar concluido: {tot_novos} novidades registradas, {tot_kw} palavras-chave novas para o Meta Ads")
    return {"novidades": tot_novos, "keywords": tot_kw}


def descobrir_fontes(ag, log=print, max_novas=10):
    """Novas fontes descobertas automaticamente: lojas Shopify de anunciantes com sinais fortes de dropshipping
    (o catalogo delas mostra os produtos que acabaram de entrar)."""
    n = 0
    for r in ag.q("""select dominio, max(coalesce(ds,0)) ds from unidades where segmento_ok=1 and coalesce(ds,0) >= 60
                     and (marca_famosa is null or marca_famosa='') group by dominio order by ds desc limit 40"""):
        loja = ag.loja(r["dominio"])
        if not loja.get("shopify"):
            continue
        fid = "auto_" + re.sub(r"\W", "_", r["dominio"])
        cur = ag.x("insert or ignore into radar_fontes (id, nome, url, tipo, regiao, categoria, modo, auto) values (?,?,?,?,?,?,?,1)",
                   fid, f"Concorrente: {r['dominio']}", "https://" + r["dominio"], "concorrente", "EUA", "concorrencia", "shopify")
        n += cur.rowcount
        if n >= max_novas:
            break
    if n:
        log(f"  Radar: {n} fontes novas descobertas automaticamente (lojas de concorrentes)")
