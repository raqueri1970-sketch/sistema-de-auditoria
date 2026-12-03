# -*- coding: utf-8 -*-
"""
Analise da LOJA do anunciante (sinais de dropshipping), sem navegador e sem login.

Le apenas paginas publicas: pagina inicial, /products.json (lojas Shopify publicam o catalogo),
a pagina/JSON do produto anunciado e a politica de envio. Nada e inventado: se uma informacao nao
foi encontrada, o campo fica vazio e o agente NAO penaliza (entra como 'sem evidencia').
"""
import gzip
import zlib
import json
import re
import time
import urllib.request
from html import unescape
from urllib.parse import urlparse, urljoin

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0.0.0 Safari/537.36")


def _contexto_ssl():
    """Certificados atualizados (certifi) - o repositorio do Windows as vezes tem raiz vencida.
    A verificacao de seguranca NUNCA e desligada."""
    import ssl
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


SSL_CTX = _contexto_ssl()


def baixar(url, timeout=20, max_bytes=3_000_000, aceitar="text/html,application/json;q=0.9,*/*;q=0.8"):
    """GET simples. Devolve (status, texto, url_final). Falha => (0, '', erro)."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": aceitar,
                                                   "Accept-Language": "en-US,en;q=0.9",
                                                   "Accept-Encoding": "gzip"})
        with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as r:
            status, final = r.status, r.geturl()
            dados = r.read(max_bytes)
            if r.headers.get("Content-Encoding") == "gzip":
                try:   # tolera conteudo cortado pelo limite de bytes
                    dados = zlib.decompressobj(16 + zlib.MAX_WBITS).decompress(dados)
                except Exception:
                    dados = b""
            cs = r.headers.get_content_charset() or "utf-8"
            return status, dados.decode(cs, errors="replace"), final
    except urllib.error.HTTPError as e:
        return e.code, "", str(e)
    except Exception as e:
        return 0, "", str(e)[:200]


def dominio_base(host):
    """'offers.papmd.com' -> 'papmd.com' (lojas independentes = dominio base diferente)."""
    host = (host or "").lower().split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    partes = host.split(".")
    if len(partes) >= 3 and partes[-2] in ("co", "com", "org", "net") and len(partes[-1]) == 2:
        return ".".join(partes[-3:])
    return ".".join(partes[-2:]) if len(partes) >= 2 else host


def _meta(html, prop):
    m = re.search(r'<meta[^>]+(?:property|name)=["\']%s["\'][^>]+content=["\']([^"\']+)' % re.escape(prop), html, re.I) \
        or re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\']%s["\']' % re.escape(prop), html, re.I)
    return unescape(m.group(1)).strip() if m else ""


def plataforma(html, headers_txt=""):
    h = html[:400000]
    if re.search(r"cdn\.shopify\.com|Shopify\.shop|myshopify\.com|shopify-section", h):
        return "Shopify"
    if re.search(r"woocommerce|wp-content/plugins/woo", h, re.I):
        return "WooCommerce"
    if re.search(r"funnelish", h, re.I):
        return "Funnelish"
    if re.search(r"clickfunnels", h, re.I):
        return "ClickFunnels"
    if re.search(r"checkoutchamp|konnektive", h, re.I):
        return "CheckoutChamp/Konnektive"
    if re.search(r"bigcommerce", h, re.I):
        return "BigCommerce"
    if re.search(r"wix\.com|wixstatic", h, re.I):
        return "Wix"
    if re.search(r"static\.squarespace|squarespace", h, re.I):
        return "Squarespace"
    if re.search(r"gempages|pagefly|replo|zipify", h, re.I):
        return "Shopify (landing page builder)"
    return ""


_PRAZO = re.compile(
    r"(\d{1,2})\s*(?:-|–|to|a)\s*(\d{1,2})\s*(business|working)?\s*days", re.I)
_PROC = re.compile(r"process\w*[^.]{0,60}?(\d{1,2})\s*(?:-|–|to)\s*(\d{1,2})\s*(?:business |working )?days", re.I)


def ler_prazos(texto):
    """Extrai prazos de envio de um texto de politica. Devolve dict ou {}."""
    t = re.sub(r"<[^>]+>", " ", texto or "")
    t = re.sub(r"\s+", " ", unescape(t))
    achados = []
    doc_envio = len(re.findall(r"shipping|delivery", t, re.I)) >= 3
    for m in _PRAZO.finditer(t):
        a, b = int(m.group(1)), int(m.group(2))
        ctx = t[max(0, m.start() - 90): m.end() + 40].lower()
        if a <= b <= 60 and (doc_envio or re.search(r"ship|deliver|arriv|transit|envio|entrega", ctx)):
            antes = t[max(0, m.start() - 45): m.start()].lower()
            depois = t[m.end(): m.end() + 45].lower()
            if "process" not in antes:
                achados.append((a, b, ctx.strip(), antes, depois[:25]))
    if not achados:
        return {}
    proc = _PROC.search(t)
    pmax = int(proc.group(2)) if proc and int(proc.group(2)) <= 15 else 0
    fora = re.compile(r"rest of the world|international|canada|united kingdom|\buk\b|europe|australia|worldwide|"
                      r"alaska|hawaii|puerto rico|\bapo\b|express|expedited|priority|overnight", re.I)
    eua = [a for a in achados if not fora.search(a[3]) and not re.search(r"alaska|hawaii|international", a[4])]
    us = [a for a in eua if re.search(r"united states|\bus\b|\bu\.s\.|\busa\b|domestic|contiguous|continental|standard",
                                      a[3] + " " + a[4], re.I)]
    entrega = (us or eua or achados)[0] if (us or eua) else max(achados, key=lambda x: x[1])
    total = entrega[1] + (pmax if pmax and "process" not in entrega[2] else 0)
    origem = ""
    m = re.search(r"(ship(?:ped|s)? from|warehouse(?:s)? in|fulfill\w* (?:center|centre) in)\s+([A-Za-z ,]{3,40})", t, re.I)
    if m:
        origem = m.group(2).strip()[:40]
    return {"prazo_min": entrega[0], "prazo_max": entrega[1], "prazo_total_max": total,
            "trecho": entrega[2][:220], "origem_envio": origem,
            "internacional": bool(re.search(r"ship\w*\s+from\s+(?:our\s+)?(?:china|overseas|asia|hong kong|international)|"
                                            r"overseas warehouse|international warehouse|warehouses? (?:in|located in) (?:china|asia)|"
                                            r"from our (?:overseas|international) (?:partners|suppliers)",
                                            t, re.I))}


def analisar_loja(link_loja, cache=None):
    """Analisa a loja do produto anunciado. Retorna dict com evidencias reais (campos vazios = nao encontrado)."""
    p = urlparse(link_loja or "")
    if not p.netloc:
        return {}
    raiz = f"{p.scheme or 'https'}://{p.netloc}"
    dom = p.netloc.lower().replace("www.", "")
    r = {"dominio": dom, "dominio_base": dominio_base(dom), "verificado_em": int(time.time()), "evidencias": []}
    st, html, final = baixar(link_loja)
    r["status_http"] = st
    if not html:
        st2, html, final = baixar(raiz + "/")
        r["status_http"] = st2 or st
    if not html:
        r["erro"] = "loja nao respondeu"
        return r
    r["plataforma"] = plataforma(html)
    r["shopify"] = r["plataforma"].startswith("Shopify")
    r["titulo_pagina"] = _meta(html, "og:title") or (re.search(r"<title>([^<]{2,200})</title>", html, re.I) or [None, ""])[1].strip()
    r["imagem_produto"] = _meta(html, "og:image")
    r["landing_dedicada"] = bool(re.search(r"^(offers?|try|get|go|shop|buy|order|lp|secure)\.", dom)) or \
        bool(re.search(r"/(pages|lp|offer|offers|special|landing)/", p.path))
    if r["imagem_produto"].startswith("//"):
        r["imagem_produto"] = "https:" + r["imagem_produto"]
    # catalogo Shopify publico
    if r["shopify"]:
        n, pagina = 0, 1
        while pagina <= 4:
            stp, js, _ = baixar(f"{raiz}/products.json?limit=250&page={pagina}", aceitar="application/json")
            try:
                prods = json.loads(js).get("products", []) if js else []
            except Exception:
                prods = []
            n += len(prods)
            if len(prods) < 250:
                break
            pagina += 1
        if n:
            r["n_produtos"] = n
        m = re.search(r"/products/([^/?#]+)", p.path)
        if m:
            stj, js, _ = baixar(f"{raiz}/products/{m.group(1)}.json", aceitar="application/json")
            try:
                pj = json.loads(js).get("product", {}) if js else {}
            except Exception:
                pj = {}
            if pj:
                r["produto_titulo"] = pj.get("title", "")
                r["produto_tipo"] = pj.get("product_type", "")
                r["produto_vendor"] = pj.get("vendor", "")
                r["produto_publicado"] = (pj.get("published_at") or pj.get("created_at") or "")[:10]
                if pj.get("images"):
                    r["imagem_produto"] = pj["images"][0].get("src", "") or r["imagem_produto"]
                r["produto_texto"] = re.sub(r"<[^>]+>", " ", pj.get("body_html") or "")[:1500]
                precos = [float(v.get("price") or 0) for v in pj.get("variants", []) if v.get("price")]
                if precos:
                    r["preco_loja"] = min(precos)
    # politica de envio
    prazos = ler_prazos(html)
    fonte_prazo = "pagina do produto" if prazos else ""
    if not prazos:
        for cam in ("/policies/shipping-policy", "/pages/shipping", "/pages/shipping-policy",
                    "/pages/shipping-information", "/pages/shipping-delivery", "/shipping-policy", "/shipping"):
            stp, txt, _ = baixar(raiz + cam)
            if stp == 200 and txt:
                prazos = ler_prazos(txt)
                if prazos:
                    fonte_prazo = cam
                    break
    if prazos:
        r.update(prazos)
        r["fonte_prazo"] = fonte_prazo
    return r


def pontos_loja(loja, marca_famosa=""):
    """Componente 'caracteristicas da loja' (max 20). Devolve (pontos, coberto, evidencias)."""
    if not loja or loja.get("erro"):
        return 0, False, []
    pts, ev = 0, []
    if loja.get("shopify"):
        pts += 5
        ev.append("Loja Shopify (sozinho nao comprova dropshipping)")
    elif loja.get("plataforma"):
        pts += 3
        ev.append(f"Loja em {loja['plataforma']} (funil/landing)")
    n = loja.get("n_produtos")
    if n is not None:
        if n <= 10:
            pts += 8
            ev.append(f"Loja com poucos produtos ({n}) - especializada")
        elif n <= 40:
            pts += 5
            ev.append(f"Catalogo pequeno ({n} produtos)")
        elif n >= 300:
            ev.append(f"Catalogo grande ({n} produtos) - perfil de varejo/marca")
    if loja.get("landing_dedicada"):
        pts += 3
        ev.append("Landing page dedicada ao produto")
    if marca_famosa:
        ev.append(f"Marca conhecida ({marca_famosa}) - referencia, nao revenda")
    else:
        pts += 4
        ev.append("Marca pouco conhecida")
    return min(20, pts), True, ev


def pontos_logistica(loja):
    """Componente 'caracteristicas logisticas' (max 10). Sem politica encontrada = nao coberto."""
    if not loja or not loja.get("prazo_max"):
        return 0, False, []
    tot = loja.get("prazo_total_max") or loja["prazo_max"]
    ev = [f"Prazo informado pela loja: {loja.get('prazo_min')}-{loja['prazo_max']} dias "
          f"(fonte: {loja.get('fonte_prazo', '?')})"]
    if loja.get("internacional"):
        ev.append("Politica cita envio internacional/armazem fora dos EUA")
    if tot >= 10 or loja.get("internacional"):
        return 10, True, ev
    if tot >= 7:
        return 7, True, ev
    if tot >= 5:
        return 3, True, ev
    ev.append("Entrega rapida (perfil de estoque nos EUA)")
    return 0, True, ev
