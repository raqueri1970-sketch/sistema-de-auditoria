# -*- coding: utf-8 -*-
"""
Pesquisa de FORNECEDORES no AliExpress pelo navegador (sem login, sem API, sem compras).

Fluxo por produto:
  1) palavras-chave em ingles (nome da loja/slug + tecnologia + parte do corpo)
  2) busca por IMAGEM quando o site oferece (envio da foto do anuncio) - se nao der, segue so com texto
  3) le os resultados (link /item/<id>.html, foto, titulo, preco, avaliacao, vendidos)
  4) compara FOTO (dHash) e TEXTO com o produto anunciado -> idêntico / semelhante / descarta
  5) abre ate 3 melhores para ler loja, prazo e se envia para os EUA
Nunca inventa link/preco: tudo vem da pagina. CAPTCHA/verificacao => para e registra (nao contorna).
"""
import os
import re
import time
import random
from urllib.parse import quote

import mm_texto as T

BASE = "https://www.aliexpress.us"
COOKIES = [{"name": "aep_usuc_f", "value": "site=usa&c_tp=USD&region=US&b_locale=en_US",
            "domain": ".aliexpress.us", "path": "/"}]
_BLOQUEIO = re.compile(r"slide to verify|captcha|unusual traffic|punish|verify you are human|"
                       r"please slide|security verification", re.I)

_URL_BLOQUEIO = re.compile(r"punish|captcha|_____tmd_____|baxia|/login", re.I)

JS_LER_CARDS = r"""() => {
  const out = [], vistos = new Set();
  for (const a of document.querySelectorAll('a[href*="/item/"]')) {
    const m = a.href.match(/\/item\/(\d{8,})\.html/);
    if (!m || vistos.has(m[1])) continue;
    let card = a;
    for (let i = 0; i < 6 && card.parentElement && card.innerText.length < 40; i++) card = card.parentElement;
    const img = (card.querySelector('img[src*="alicdn"]') || card.querySelector('img'));
    const txt = card.innerText || '';
    if (!img || txt.length < 10) continue;
    vistos.add(m[1]);
    const tit = (card.querySelector('h3, h1, [title]') || {}).textContent || (img.alt || '');
    out.push({item_id: m[1], url: 'https://www.aliexpress.us/item/' + m[1] + '.html',
              foto: img.src || img.getAttribute('data-src') || '', titulo: tit.trim().slice(0, 200), texto: txt.slice(0, 600)});
    if (out.length >= 40) break;
  }
  return out;
}"""


def _preco(txt):
    m = re.search(r"(US\s?\$|\$)\s?(\d+[.,]?\d*)", txt or "")
    return f"US ${m.group(2)}" if m else ""


def _vendidos(txt):
    m = re.search(r"([\d,.]+\+?k?\+?)\s*sold", txt or "", re.I)
    return m.group(1) + " vendidos" if m else ""


def _nota(txt):
    m = re.search(r"(?<![\d.])([1-5]\.\d)(?![\d.%])", txt or "")
    return m.group(1) if m else ""


def _sim_texto(a, b):
    ta, tb = set(T.tokens(a)), set(T.tokens(b))
    if not ta or not tb:
        return 0.0
    base = len(ta & tb) / min(len(ta), len(tb))
    return min(1.0, base)


def _hash_url(req, url, pasta, nome):
    """Baixa a miniatura (via contexto do navegador) e devolve o dHash."""
    import mm_agente as A
    if not url:
        return ""
    if url.startswith("//"):
        url = "https:" + url
    arq = os.path.join(pasta, nome + ".jpg")
    try:
        if not os.path.exists(arq):
            r = req.get(url, timeout=20000)
            if not r.ok or len(r.body()) < 500:
                return ""
            os.makedirs(pasta, exist_ok=True)
            with open(arq, "wb") as f:
                f.write(r.body())
        return A.dhash(arq)
    except Exception:
        return ""


def _abrir(page, url):
    page.goto(url, wait_until="domcontentloaded", timeout=60000)
    time.sleep(random.uniform(3.5, 6))
    corpo = page.inner_text("body")[:4000]
    if _BLOQUEIO.search(corpo) or _URL_BLOQUEIO.search(page.url or ""):
        return None
    return corpo


def _busca_imagem(page, foto_local):
    """Tenta a busca por imagem do proprio site. Devolve True se a pagina de resultados abriu."""
    if not foto_local or not os.path.exists(foto_local):
        return False
    try:
        page.goto(BASE + "/", wait_until="domcontentloaded", timeout=60000)
        time.sleep(random.uniform(3, 5))
        inp = page.locator('input[type="file"]')
        if not inp.count():
            cam = page.locator('[class*="camera"], [class*="image-search"], [aria-label*="image" i]')
            if cam.count():
                cam.first.click(timeout=4000)
                time.sleep(2)
                inp = page.locator('input[type="file"]')
        if not inp.count():
            return False
        inp.first.set_input_files(foto_local, timeout=10000)
        page.wait_for_url(re.compile(r"(imageSearch|image_search|searchByImage|/w/)", re.I), timeout=25000)
        time.sleep(random.uniform(4, 6))
        return not (_BLOQUEIO.search(page.inner_text("body")[:4000]) or _URL_BLOQUEIO.search(page.url or ""))
    except Exception:
        return False


def _detalhe(page, it):
    """Abre o item para ler loja, prazo, envio aos EUA, nota e vendidos."""
    corpo = _abrir(page, it["url"])
    if corpo is None:
        it["detalhe_erro"] = "verificacao de seguranca na pagina do item (dados da busca mantidos)"
        it["envia_eua"] = it.get("envia_eua") or "nao confirmado"
        return it
    try:
        txt = page.inner_text("body")[:20000]
    except Exception:
        txt = corpo
    loja = ""
    try:
        for el in page.locator('a[href*="/store/"]').all()[:6]:
            for linha in (el.inner_text(timeout=3000) or "").split("\n"):
                linha = re.sub(r"^\s*(sold by|by)\s*", "", linha.strip(), flags=re.I)
                linha = re.sub(r"\s*\(.*$", "", linha).strip()
                if len(linha) >= 3 and not re.fullmatch(r"(store|visit store|follow(ed)?|message|contact|top brand|choice)", linha, re.I):
                    loja = linha[:80]
                    break
            if loja:
                break
    except Exception:
        pass
    it["loja"] = loja or it.get("loja", "")
    m = re.search(r"(?:Delivery|Estimated delivery|Arrives?)[^\n]{0,15}?:?\s*([A-Z][a-z]{2}\s\d{1,2}\s?[-–]\s?(?:[A-Z][a-z]{2}\s)?\d{1,2})", txt)
    it["prazo"] = m.group(1) if m else it.get("prazo", "")
    if re.search(r"can(?:'|no)t (?:be )?ship|not ship to|does not ship|no shipping to", txt, re.I):
        it["envia_eua"] = "nao"
    elif re.search(r"ship(?:s|ping)? to\s*:?\s*(?:the )?united states|to united states|free shipping|delivery:", txt, re.I):
        it["envia_eua"] = "sim"
    else:
        it["envia_eua"] = "nao confirmado"
    it["avaliacao"] = it.get("avaliacao") or _nota(txt[:3000])
    it["vendidos"] = it.get("vendidos") or _vendidos(txt[:5000])
    it["preco"] = it.get("preco") or _preco(txt[:5000])
    return it


def buscar_fornecedores(ctx, produto, pasta_tmp, log=print, max_itens=3):
    """produto = {'nome','consultas':[...],'imagens':[...],'dhashes':[...],'imagem_loja','tecnologia'}
    Retorna (status, itens, detalhe). status: identico | semelhante | nao_localizado | bloqueado | erro"""
    import mm_agente as A
    page = ctx.new_page()
    try:
        try:
            ctx.add_cookies(COOKIES)
        except Exception:
            pass
        ref_hashes = [h for h in produto.get("dhashes", []) if h]
        # foto de referencia: foto da loja (melhor) ou do criativo
        foto_ref = ""
        if produto.get("imagem_loja"):
            h = _hash_url(ctx.request, produto["imagem_loja"], pasta_tmp, "ref_" + produto["produto_id"])
            if h:
                ref_hashes.append(h)
                foto_ref = os.path.join(pasta_tmp, "ref_" + produto["produto_id"] + ".jpg")
        if not foto_ref:
            foto_ref = next((p for p in produto.get("imagens", []) if p and os.path.exists(p)), "")
        candidatos, metodos = {}, []
        if _busca_imagem(page, foto_ref):
            metodos.append("imagem")
            for c in page.evaluate(JS_LER_CARDS):
                c["consulta"] = "(busca por imagem)"
                c["metodo"] = "imagem"
                candidatos[c["item_id"]] = c
        for q in produto.get("consultas", [])[:3]:
            url = f"{BASE}/w/wholesale-{quote(q.replace(' ', '-'))}.html?SearchText={quote(q)}&shipCountry=us"
            corpo = _abrir(page, url)
            if corpo is None:
                return "bloqueado", [], "AliExpress pediu verificacao de seguranca (nao contornada)"
            page.mouse.wheel(0, 2500)
            time.sleep(random.uniform(1.5, 2.5))
            metodos.append("texto")
            for c in page.evaluate(JS_LER_CARDS):
                if c["item_id"] not in candidatos:
                    c["consulta"] = q
                    c["metodo"] = "texto"
                    candidatos[c["item_id"]] = c
        if not candidatos:
            return "nao_localizado", [], "nenhum resultado legivel"
        nome_ref = " ".join([produto.get("nome") or ""] + produto.get("consultas", []))
        avaliados = []
        for c in list(candidatos.values())[:45]:
            st = _sim_texto(nome_ref, c["titulo"] or c["texto"])
            h = _hash_url(ctx.request, c["foto"], pasta_tmp, "ali_" + c["item_id"]) if ref_hashes else ""
            dist = min((A.hamming(h, r) for r in ref_hashes), default=64) if h else 64
            si = max(0.0, 1 - dist / 32) if h else 0.0
            sim = round(0.6 * si + 0.4 * st, 3) if h else round(0.85 * st, 3)
            # IDENTICO exige foto equivalente (dHash proximo). So texto -> no maximo SEMELHANTE.
            classe = "identico" if (h and dist <= 10 and st >= 0.3) else "semelhante" if sim >= 0.5 else ""
            if classe:
                c.update({"similaridade": sim, "classe": classe, "dist_foto": dist if h else None,
                          "preco": _preco(c["texto"]), "vendidos": _vendidos(c["texto"]), "avaliacao": _nota(c["texto"])})
                avaliados.append(c)
        avaliados.sort(key=lambda c: (c["classe"] != "identico", -c["similaridade"]))
        escolhidos, detalhe_ok = [], True
        for c in avaliados[:max_itens + 2]:
            if detalhe_ok:
                _detalhe(page, c)
                if c.get("detalhe_erro"):
                    detalhe_ok = False   # verificacao de seguranca: nao abre mais itens (nao contorna)
                time.sleep(random.uniform(2, 4))
            else:
                c["envia_eua"] = c.get("envia_eua") or "nao confirmado"
                c["detalhe_erro"] = "pagina do item nao aberta (verificacao anterior)"
            if c.get("envia_eua") != "nao":
                escolhidos.append(c)
            if len(escolhidos) >= max_itens:
                break
        if not escolhidos:
            return "nao_localizado", [], f"{len(candidatos)} resultados lidos, nenhum compativel ({'/'.join(metodos)})"
        status = "identico" if any(c["classe"] == "identico" for c in escolhidos) else "semelhante"
        obs = " · paginas dos itens pediram verificacao: prazo/loja nao confirmados" if not detalhe_ok else ""
        return status, escolhidos, f"{len(candidatos)} resultados lidos ({'/'.join(dict.fromkeys(metodos))}){obs}"
    except Exception as e:
        return "erro", [], str(e).splitlines()[0][:200]
    finally:
        try:
            page.close()
        except Exception:
            pass
