/* Ponto mensal · núcleo de leitura do Espelho de Ponto do AbsisRH ("PONTOS <MÊS> <ANO>.pdf")
   Usado pela tela "Mês a mês e acumulado do ano" (faltas-atrasos/mensal.html), pelo módulo Faltas e
   Atrasos (para mandar ao histórico um espelho de outro mês) e pela conferência em Node.
   Lê o texto da página (pdf.js no navegador ou pdftotext -layout) sem depender da posição das colunas.

   Regras por dia (minutos; tolerância 15 min/dia, política da empresa — igual ao módulo Faltas e Atrasos):
   - Afastado: observação INSS (doença), ACIDENTE (acidente de trabalho) ou LIC MAT (licença-maternidade).
   - Férias: observação FERIAS (informativo, não entra no absenteísmo).
   - Atestado: observação ATESTADO / COMP MED / DEC MED ou verba ATEH/ATES/ABCM. Dias = verba ATES (dia inteiro,
     corridos, igual ao total do AbsisRH); dia com atestado só de algumas horas = "atestado de horas".
     Horas = ATEH + ABCM (iguais ao AbsisRH). Dias seguidos = 1 atestado (episódio).
   - Falta: verba FALT ou observação FALT ADV (lançada para desconto na folha); horas = FALT (igual ao AbsisRH). "Falta no banco" = dia com horas previstas,
     sem nenhuma batida e sem justificativa (ou FALT ADV sem verba FALT), debitado inteiro no banco de horas.
   - Atraso/saída antecipada: dia com batidas e sem justificativa, horas previstas − trabalhadas > 15 min.
   - Absenteísmo = (faltas + faltas no banco + atrasos + atestados) ÷ horas previstas fora de afastamento/férias. */
(function (root) {
  'use strict';
  var TOL = 15;
  var JUST = /ATEST|FERIAS|LIC|INSS|ACIDENTE|DEC MED|AMAMENT|SERV EXT|CURSO|COMP|ABON|RESC|FERIADO|FOLGA|REPOUSO|ACFAM|ACOMP|OBITO|LUTO|GALA|CASAMENT|NOJO|DOA|JUR|ELEI|PERIODIC/i;
  var MESES = ['JAN', 'FEV', 'MAR', 'ABR', 'MAI', 'JUN', 'JUL', 'AGO', 'SET', 'OUT', 'NOV', 'DEZ'];
  var AFAST = { INSS: 'Doença (INSS)', ACID: 'Acidente de trabalho', MAT: 'Licença-maternidade' };

  function code(v) { return String(v == null ? '' : v).trim().replace(/\.0+$/, '').replace(/\s+/g, '').replace(/^0+(?=\d{5,})/, ''); }
  function val(s) {
    s = String(s).trim();
    var neg = s.charAt(0) === '-'; if (neg) s = s.slice(1);
    if (s.indexOf(':') >= 0) { var p = s.split(':'); var m = (+p[0]) * 60 + (+p[1]); return { min: neg ? -m : m }; }
    var q = Number(s); return { q: neg ? -q : q };
  }
  function iso(dm, P) {
    var d = +dm.slice(0, 2), m = +dm.slice(3, 5), y = P ? P.anoFim : 2000;
    if (P && m > P.mesFim) y = P.anoFim - 1;
    return y + '-' + String(m).padStart(2, '0') + '-' + String(d).padStart(2, '0');
  }
  function br2iso(s) { var p = s.split('/'); return (2000 + (+p[2])) + '-' + p[1] + '-' + p[0]; }

  /* Período do espelho: "Periodo.....: FEV/2026 21/01/26 - 20/02/26" */
  function periodo(txt) {
    var m = String(txt).match(/Periodo\.+:\s*([A-Z]{3})\/(\d{4})\s+(\d\d\/\d\d\/\d\d)\s*-\s*(\d\d\/\d\d\/\d\d)/);
    if (!m) return null;
    var mi = MESES.indexOf(m[1]); if (mi < 0) return null;
    var ini = br2iso(m[3]), fim = br2iso(m[4]);
    return { competencia: m[2] + '-' + String(mi + 1).padStart(2, '0'), rotulo: m[1] + '/' + m[2], ini: ini, fim: fim, anoFim: +fim.slice(0, 4), mesFim: +fim.slice(5, 7) };
  }

  var VER = /([A-Z]{4})-[^:]*?:\s*(-?\d+[.:]\d+)/g;
  var DAY = /^\s*(\d\d\/\d\d) (SEG|TER|QUA|QUI|SEX|SAB|DOM)\b(.*)$/;

  /* Texto (com marcadores "@@PAGE n" opcionais) → colaboradores com os dias */
  function parse(txt) {
    var lines = String(txt).split('\n'), emps = [], e = null, cur = null, mode = 'head', pg = 1;
    function add(s, into) { var m; VER.lastIndex = 0; while ((m = VER.exec(s))) { var x = val(m[2]); if (x.min != null) into.v[m[1]] = (into.v[m[1]] || 0) + x.min; else into.q[m[1]] = (into.q[m[1]] || 0) + x.q; } }
    for (var i = 0; i < lines.length; i++) {
      var ln = lines[i], mk = ln.match(/^@@PAGE (\d+)/);
      if (mk) { pg = +mk[1]; continue; }
      if (/Funcionario\.:/.test(ln)) {
        e = { pg: [pg, pg], name: ((ln.match(/Funcionario\.:\s*(.+?)\s+-\s+CPF/) || [])[1] || '').replace(/\s+/g, ' ').trim(), code: code((ln.match(/Codigo\.+:\s*(\d+)/) || [])[1]), lot: '', cargo: '', adm: '', estab: '', days: [], tot: {} };
        emps.push(e); cur = null; mode = 'head'; continue;
      }
      if (!e) continue;
      if (/TOTAIS DO PERIODO|SOMA DAS VERBAS|^\s*\d\d\/\d\d (SEG|TER|QUA|QUI|SEX|SAB|DOM)\b/.test(ln)) e.pg[1] = pg;
      if (mode === 'head') {
        var t;
        if ((t = ln.match(/Estabelec\.+:\s*(.+?)\s+-\s+CGC/))) e.estab = t[1].trim();
        if ((t = ln.match(/Lotacao\.+:\s*(.+?)\s*$/))) e.lot = t[1].replace(/\s+/g, ' ').trim();
        if ((t = ln.match(/Cargo\.+:\s*(.+?)\s*$/))) e.cargo = t[1].replace(/\s+/g, ' ').trim();
        if ((t = ln.match(/Admissao\.:\s*(\d\d\/\d\d\/\d\d)/))) e.adm = br2iso(t[1]);
        if ((t = ln.match(/Codigo\.+:\s*(\d+)/)) && !e.code) e.code = code(t[1]);
        if (/\bDATA\b.*\bOBSERV\b/.test(ln)) mode = 'days';
        continue;
      }
      if (/SOMA DAS VERBAS/.test(ln)) { mode = 'soma'; cur = null; continue; }
      if (/TOTAIS DO PERIODO/.test(ln)) mode = 'tot';
      if (mode === 'tot') { var m2; VER.lastIndex = 0; while ((m2 = VER.exec(ln))) if (m2[2].indexOf(':') < 0) e.tot[m2[1]] = Number(m2[2]); continue; }
      if (mode !== 'days') continue;
      var d = ln.match(DAY);
      if (d) {
        var rest = d[3], k = rest.search(/[A-Z]{4}-/), left = k >= 0 ? rest.slice(0, k) : rest;
        cur = { d: d[1], wd: d[2], t: left.match(/\b\d\d:\d\d\b/g) || [], obs: left.replace(/\b\d\d:\d\d\b/g, '').replace(/\s+/g, ' ').trim(), v: {}, q: {} };
        e.days.push(cur); if (k >= 0) add(rest.slice(k), cur);
      } else if (cur && /[A-Z]{4}-/.test(ln) && !/^\s*-{5}/.test(ln)) add(ln, cur);
    }
    return emps;
  }

  function lojaDe(lot) { var m = String(lot || '').match(/^\s*(\d{3,4})\b/); return m ? +m[1] : null; }

  /* Um colaborador no mês */
  function pessoa(e, P) {
    var r = { c: e.code, n: e.name, lt: e.lot, cg: e.cargo, lj: lojaDe(e.lot), pg: e.pg, nd: e.days.length,
      prev: 0, fD: 0, fM: 0, fbD: 0, fbM: 0, aD: 0, aM: 0, tD: 0, tM: 0, tE: 0, tP: 0, xD: 0, xT: '', feD: 0, resc: 0,
      sa: e.tot.SANT == null ? null : e.tot.SANT, sd: e.tot.SDBH == null ? null : e.tot.SDBH,
      dF: [], dFb: [], dA: [], dT: [], dX: [] };
    var xTipos = {}, lastAt = null;
    e.days.forEach(function (d) {
      var v = d.v, q = d.q, o = d.obs, prev = v.HRPV || 0, dt = iso(d.d, P), tag = d.d;
      var afast = /^INSS/.test(o) ? 'INSS' : /^ACIDENTE/.test(o) ? 'ACID' : /^LIC MAT/.test(o) ? 'MAT' : '';
      if (afast) { r.xD++; xTipos[afast] = (xTipos[afast] || 0) + 1; r.dX.push(tag); lastAt = null; return; }
      if (/^FERIAS/.test(o)) { r.feD++; lastAt = null; return; }
      if (/^RESC/.test(o)) { r.resc = 1; return; }
      if (/^LIC/.test(o)) return;
      var atest = /ATESTADO|COMP MED|DEC MED/.test(o) || v.ATEH != null || q.ATES != null || v.ABCM != null;
      var falta = (v.FALT || 0) > 0 || (/^FALT/.test(o) && !d.t.length);
      if (atest) {
        var m = (v.ATEH || 0) + (v.ABCM || 0);
        r.tM += m; if ((q.ATES || 0) > 0) r.tD++; else r.tP++; r.dT.push(tag);
        if (m > 0 || d.t.length) r.prev += prev;
        var prevDay = lastAt ? new Date(Date.parse(dt) - 864e5).toISOString().slice(0, 10) : null;
        if (!lastAt || prevDay !== lastAt) r.tE++;
        lastAt = dt;
        if (falta) { r.fM += v.FALT || 0; r.dF.push(tag); }
        return;
      }
      lastAt = null;
      if (falta && !(v.FALT > 0) && (v.DEBT || 0) > 0) { r.prev += prev; r.fbD++; r.fbM += v.DEBT; r.dFb.push(tag); return; }
      if (falta) { r.prev += prev; r.fD++; r.fM += v.FALT || 0; r.dF.push(tag); return; }
      if (JUST.test(o) && !/^(ATRA|FALT)/.test(o)) return;
      r.prev += prev;
      if (!d.t.length && prev > 0 && !o && (v.DEBT || 0) >= prev - TOL) { r.fbD++; r.fbM += v.DEBT; r.dFb.push(tag); return; }
      if (d.t.length && prev > 0 && v.HRTR != null) {
        var s = prev - v.HRTR; if (s > TOL) { r.aD++; r.aM += s; r.dA.push(tag); }
      }
    });
    var best = '', bn = 0; Object.keys(xTipos).forEach(function (k) { if (xTipos[k] > bn) { bn = xTipos[k]; best = k; } });
    r.xT = best;
    ['dF', 'dFb', 'dA', 'dT', 'dX'].forEach(function (k) { r[k] = r[k].join(' '); });
    return r;
  }

  function totais(pp, P) {
    var T = { pessoas: pp.length, prevMin: 0, quadro: 0,
      falta: { pessoas: 0, dias: 0, min: 0, banco: { pessoas: 0, dias: 0, min: 0 } },
      atraso: { pessoas: 0, dias: 0, min: 0 },
      atestado: { pessoas: 0, dias: 0, min: 0, episodios: 0, parciais: 0 },
      afast: { pessoas: 0, dias: 0, mesInteiro: 0, tipos: { INSS: { pessoas: 0, dias: 0 }, ACID: { pessoas: 0, dias: 0 }, MAT: { pessoas: 0, dias: 0 } } },
      ferias: { pessoas: 0, dias: 0 }, rescisao: 0,
      banco: { neg: { pessoas: 0, horas: 0 }, pos: { pessoas: 0, horas: 0 } } };
    pp.forEach(function (r) {
      T.prevMin += r.prev; if (r.xD < r.nd) T.quadro++;
      if (r.fD || r.fM) { T.falta.pessoas++; T.falta.dias += r.fD; T.falta.min += r.fM; }
      if (r.fbD) { T.falta.banco.pessoas++; T.falta.banco.dias += r.fbD; T.falta.banco.min += r.fbM; }
      if (r.aD) { T.atraso.pessoas++; T.atraso.dias += r.aD; T.atraso.min += r.aM; }
      if (r.tD || r.tP) { T.atestado.pessoas++; T.atestado.dias += r.tD; T.atestado.min += r.tM; T.atestado.episodios += r.tE; T.atestado.parciais += r.tP; }
      if (r.xD) { T.afast.pessoas++; T.afast.dias += r.xD; if (r.xD >= r.nd) T.afast.mesInteiro++; var t = T.afast.tipos[r.xT]; if (t) { t.pessoas++; t.dias += r.xD; } }
      if (r.feD) { T.ferias.pessoas++; T.ferias.dias += r.feD; }
      if (r.resc) T.rescisao++;
      if (r.sd != null && r.sd < 0) { T.banco.neg.pessoas++; T.banco.neg.horas += r.sd; }
      if (r.sd != null && r.sd > 0) { T.banco.pos.pessoas++; T.banco.pos.horas += r.sd; }
    });
    var perd = T.falta.min + T.falta.banco.min + T.atraso.min + T.atestado.min;
    T.perdidoMin = perd; T.absenteismo = T.prevMin ? perd / T.prevMin : 0;
    T.banco.neg.horas = Math.round(T.banco.neg.horas * 100) / 100; T.banco.pos.horas = Math.round(T.banco.pos.horas * 100) / 100;
    return T;
  }

  /* Texto do PDF → resumo do mês (o que vai para a base) */
  function resumir(txt, arquivo) {
    var P = periodo(txt); if (!P) throw new Error('Não encontrei o período ("Periodo.....: MÊS/ANO dd/mm/aa - dd/mm/aa"). O arquivo é um Espelho de Ponto do AbsisRH?');
    var emps = parse(txt); if (!emps.length) throw new Error('Não encontrei colaboradores ("Funcionario.:") no PDF.');
    var outros = {}; String(txt).replace(/Periodo\.+:\s*([A-Z]{3}\/\d{4})/g, function (_, x) { outros[x] = (outros[x] || 0) + 1; });
    if (Object.keys(outros).length > 1) throw new Error('O PDF mistura períodos (' + Object.keys(outros).join(', ') + '). Envie um espelho por mês.');
    var seen = {}, pp = [];
    emps.forEach(function (e) { var r = pessoa(e, P); var k = r.c || r.n; if (seen[k]) { r.dup = 1; } seen[k] = 1; pp.push(r); });
    return { competencia: P.competencia, rotulo: P.rotulo, ini: P.ini, fim: P.fim, arquivo: arquivo || '', paginas: emps.length ? emps[emps.length - 1].pg[1] : 0, totais: totais(pp, P), pessoas: pp };
  }

  /* ===== Navegador: texto do PDF (pdf.js), compactação e base ===== */
  var REGRA = 'pm-v1';
  function loadScript(src) { return new Promise(function (ok, err) { var s = document.createElement('script'); s.src = src; s.onload = ok; s.onerror = function () { err(new Error('Não carregou ' + src)); }; document.head.appendChild(s); }); }
  async function pdfLib() {
    if (root.pdfjsLib) return root.pdfjsLib;
    await loadScript('https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.min.js');
    root.pdfjsLib.GlobalWorkerOptions.workerSrc = 'https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.worker.min.js';
    return root.pdfjsLib;
  }
  /* Mesma reconstrução de linhas do módulo Faltas e Atrasos (faPdfText) */
  async function pdfText(buf, onp) {
    var lib = await pdfLib(), doc = await lib.getDocument({ data: new Uint8Array(buf) }).promise, out = [];
    for (var p = 1; p <= doc.numPages; p++) {
      out.push('@@PAGE ' + p);
      var tc = await (await doc.getPage(p)).getTextContent(), rows = new Map(), cw = 0, n = 0;
      tc.items.forEach(function (it) { if (!it.str || !it.str.trim()) return; var y = Math.round(it.transform[5]); if (!rows.has(y)) rows.set(y, []); rows.get(y).push(it); if (it.str.length > 3) { cw += it.width / it.str.length; n++; } });
      cw = n ? cw / n : 5;
      Array.from(rows.entries()).sort(function (a, b) { return b[0] - a[0]; }).forEach(function (en) {
        var its = en[1].sort(function (a, b) { return a.transform[4] - b.transform[4]; }), s = '';
        its.forEach(function (it) { var col = Math.round(it.transform[4] / cw); if (s.length < col) s += ' '.repeat(col - s.length); else if (s.length && !s.endsWith(' ')) s += ' '; s += it.str; });
        out.push(s);
      });
      out.push('');
      if (onp && p % 20 === 0) await onp(p, doc.numPages);
    }
    return out.join('\n');
  }
  async function gz(obj) {
    var b = await new Response(new Blob([JSON.stringify(obj)]).stream().pipeThrough(new CompressionStream('gzip'))).arrayBuffer(), u = new Uint8Array(b), s = '';
    for (var i = 0; i < u.length; i += 32768) s += String.fromCharCode.apply(null, u.subarray(i, i + 32768));
    return btoa(s);
  }
  async function gunz(b64) {
    var bin = atob(b64), u = new Uint8Array(bin.length); for (var i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i);
    return JSON.parse(await new Response(new Blob([u]).stream().pipeThrough(new DecompressionStream('gzip'))).text());
  }
  function caminhoPdf(nome, tam) { return 'espelhos/' + String(nome).normalize('NFKD').replace(/[^\w.-]+/g, '_') + '_' + tam + '.pdf'; }
  /* Grava o mês na base (um registro por competência; enviar de novo substitui) */
  async function salvar(sb, R, pdfPath) {
    var row = { tenant_id: 'esposende', competencia: R.competencia, rotulo: R.rotulo, periodo_ini: R.ini, periodo_fim: R.fim, arquivo: R.arquivo, pdf_path: pdfPath || null, paginas: R.paginas, pessoas: R.pessoas.length, totais: R.totais, dados_gz: await gz(R.pessoas), regra: REGRA };
    var res = await sb.from('rh_ponto_mensal').upsert(row, { onConflict: 'tenant_id,competencia' });
    if (res.error) throw res.error;
    return row;
  }
  /* Texto já lido de um PDF → guarda o PDF no bucket privado (se ainda não estiver) e grava o mês */
  async function guardar(sb, R, file) {
    var path = caminhoPdf(file.name, file.size);
    var up = await sb.storage.from('rh-espelhos').upload(path, file, { upsert: true, contentType: 'application/pdf' });
    if (up.error) { console.warn('[Ponto mensal] PDF:', up.error.message); path = null; }
    await salvar(sb, R, path);
    return path;
  }

  root.PontoMensal = { TOL: TOL, AFAST: AFAST, MESES: MESES, REGRA: REGRA, periodo: periodo, parse: parse, resumir: resumir, totais: totais, lojaDe: lojaDe, code: code,
    pdfLib: pdfLib, pdfText: pdfText, gz: gz, gunz: gunz, caminhoPdf: caminhoPdf, salvar: salvar, guardar: guardar };
  if (typeof module !== 'undefined' && module.exports) module.exports = root.PontoMensal;
})(typeof window !== 'undefined' ? window : globalThis);
