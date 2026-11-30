-- A extração de PDFs do WhatsApp registra recibos completos com a página de origem.
-- Agrupar esses lançamentos por fornecedor e data somaria comprovantes distintos.
CREATE OR REPLACE FUNCTION obras_interno.consolidar_nota(p_nota text)
 RETURNS integer
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public'
AS $function$
declare g record; v_keep uuid; v_resto uuid[]; v_n int := 0;
begin
  -- Só notas ainda sem pagamento: o que já foi pago fica como está (o pagamento aponta para os itens).
  for g in
    select public.obras_norm_forn(fornecedor) f, data_despesa d, coalesce(regexp_replace(autenticacao, '[[:space:]]', '', 'g'), '') a,
           array_agg(id order by length(wa_msg_id), wa_msg_id) ids, sum(valor) total, count(*) n,
           string_agg(coalesce(nullif(trim(descricao), ''), 'item') || ' R$ ' || replace(to_char(valor, 'FM9999990.00'), '.', ','), '; ' order by length(wa_msg_id), wa_msg_id) itens
      from public.obras_comprovantes c
     where public.obras_nota_de(wa_msg_id, arquivo_path, id) = p_nota and origem = 'whatsapp' and status = 'lancado'
       and tipo_doc in ('cupom_fiscal', 'nf', 'nfs', 'recibo') and situacao_pagamento = 'a_pagar'
       and not (lower(coalesce(c.arquivo_nome, c.arquivo_path, '')) like '%.pdf'
                and jsonb_typeof(c.ia_json->'pagina') is not distinct from 'number')
       and not exists (select 1 from public.obras_pagamento_itens i where i.comprovante_id = c.id)
     group by 1, 2, 3 having count(*) > 1
  loop
    v_keep := g.ids[1];
    v_resto := g.ids[2:array_length(g.ids, 1)];
    update public.obras_comprovantes set status = 'agrupado', updated_at = now(),
           descricao = left('Item somado na nota ' || coalesce((select wa_msg_id from public.obras_comprovantes where id = v_keep), '') || ': ' || coalesce(descricao, ''), 500)
     where id = any(v_resto);
    update public.obras_comprovantes set valor = g.total, updated_at = now(),
           descricao = left('Nota com ' || g.n || ' itens: ' || g.itens, 2000)
     where id = v_keep;
    perform public.obras_pag_evento(null, v_keep, (select responsavel from public.obras_comprovantes where id = v_keep), 'NOTA_TOTALIZADA', 'Sistema',
      jsonb_build_object('itens', g.n, 'total', g.total));
    v_n := v_n + 1;
  end loop;
  return v_n;
end $function$;

-- Usa a mesma configuração para recompor o fundo no saldo e para classificar a sobra do PIX.
create or replace function obras_interno.fundo_fixo(p_prest text)
returns numeric
language sql
stable
set search_path = ''
as $function$
  select coalesce((
    select f.valor from public.obras_fundo_prestador f where f.prestador = p_prest
  ), 10000::numeric)
$function$;

create or replace view public.obras_saldo_prestador as
WITH d AS (
         SELECT obras_despesas_pagamento.prestador,
            count(*) FILTER (WHERE obras_despesas_pagamento.saldo > 0::numeric) AS itens_abertos,
            COALESCE(sum(obras_despesas_pagamento.saldo), 0::numeric) AS em_aberto,
            count(*) FILTER (WHERE obras_despesas_pagamento.situacao = 'parcial'::text) AS itens_parciais,
            COALESCE(sum(obras_despesas_pagamento.valor_reservado), 0::numeric) AS com_financeiro,
            min(obras_despesas_pagamento.semana) FILTER (WHERE obras_despesas_pagamento.saldo > 0::numeric) AS semana_mais_antiga,
            count(DISTINCT obras_despesas_pagamento.semana) FILTER (WHERE obras_despesas_pagamento.saldo > 0::numeric) AS semanas_abertas,
            COALESCE(sum(obras_despesas_pagamento.criticos) FILTER (WHERE obras_despesas_pagamento.saldo > 0::numeric), 0::numeric) AS criticos,
            COALESCE(sum(obras_despesas_pagamento.atencoes) FILTER (WHERE obras_despesas_pagamento.saldo > 0::numeric), 0::numeric) AS atencoes,
            COALESCE(sum(obras_despesas_pagamento.valor) FILTER (WHERE obras_despesas_pagamento.status = 'lancado'::text AND obras_despesas_pagamento.situacao <> 'recusado'::text), 0::numeric) AS total_despesas,
            COALESCE(sum(obras_despesas_pagamento.valor_pago) FILTER (WHERE obras_despesas_pagamento.status = 'lancado'::text), 0::numeric) AS total_pago_despesas,
            count(*) FILTER (WHERE obras_despesas_pagamento.status = 'pendente_leitura'::text) AS pendentes_leitura
           FROM obras_despesas_pagamento
          WHERE obras_despesas_pagamento.prestador IS NOT NULL AND obras_despesas_pagamento.status <> 'pagamento'::text AND NOT (obras_despesas_pagamento.prestador IN ( SELECT n.nome
                   FROM obras_pagador_nomes n))
          GROUP BY obras_despesas_pagamento.prestador
        ), a AS (
         SELECT obras_adiantamentos.prestador,
            sum(obras_adiantamentos.valor) FILTER (WHERE obras_adiantamentos.tipo <> 'glosa'::text) AS adiantado,
            sum(obras_adiantamentos.valor) FILTER (WHERE obras_adiantamentos.tipo = 'glosa'::text) AS glosas
           FROM obras_adiantamentos
          WHERE NOT obras_adiantamentos.cancelado
          GROUP BY obras_adiantamentos.prestador
        ), p AS (
         SELECT obras_pagamentos.prestador,
            sum(obras_pagamentos.valor_abatido) AS abatido,
            max(obras_pagamentos.pago_em) AS ultimo_pagamento,
            sum(obras_pagamentos.valor_pago) FILTER (WHERE obras_pagamentos.status = ANY (ARRAY['pago'::text, 'auditado'::text, 'pendencia'::text])) AS pago_em_lotes,
            count(*) FILTER (WHERE obras_pagamentos.status = 'pendencia'::text) AS pagamentos_pendencia
           FROM obras_pagamentos
          WHERE obras_pagamentos.status <> 'cancelado'::text
          GROUP BY obras_pagamentos.prestador
        ), r AS (
         SELECT DISTINCT ON (obras_remetentes.nome) obras_remetentes.nome,
            obras_remetentes.pix_tipo,
            obras_remetentes.pix_chave,
            obras_remetentes.titular,
            obras_remetentes.banco,
            obras_remetentes.agencia,
            obras_remetentes.conta
           FROM obras_remetentes
          WHERE obras_remetentes.ativo
          ORDER BY obras_remetentes.nome, (obras_remetentes.pix_chave IS NOT NULL) DESC
        )
 SELECT COALESCE(d.prestador, a.prestador) AS prestador,
    COALESCE(d.itens_abertos, 0::bigint) AS itens_abertos,
    COALESCE(d.em_aberto, 0::numeric) AS em_aberto,
    COALESCE(d.itens_parciais, 0::bigint) AS itens_parciais,
    COALESCE(d.com_financeiro, 0::numeric) AS com_financeiro,
    d.semana_mais_antiga,
    COALESCE(d.semanas_abertas, 0::bigint) AS semanas_abertas,
    GREATEST(COALESCE(a.adiantado, 0::numeric) - COALESCE(p.abatido, 0::numeric), 0::numeric) AS adiantamento_disponivel,
    GREATEST(
        CASE
            WHEN f.valor IS NOT NULL THEN
                f.valor - (GREATEST(COALESCE(a.adiantado, 0::numeric) - COALESCE(p.abatido, 0::numeric), 0::numeric)
                    - COALESCE(d.em_aberto, 0::numeric) - COALESCE(d.com_financeiro, 0::numeric))
            WHEN GREATEST(COALESCE(a.adiantado, 0::numeric) - COALESCE(p.abatido, 0::numeric), 0::numeric) > 0::numeric THEN COALESCE(f.valor, 10000::numeric) - (GREATEST(GREATEST(COALESCE(a.adiantado, 0::numeric) - COALESCE(p.abatido, 0::numeric), 0::numeric), 10000::numeric) - COALESCE(d.em_aberto, 0::numeric) - COALESCE(d.com_financeiro, 0::numeric))
            ELSE COALESCE(d.em_aberto, 0::numeric) + COALESCE(d.com_financeiro, 0::numeric)
        END, 0::numeric) AS saldo_devedor,
    COALESCE(d.criticos, 0::numeric) AS criticos,
    COALESCE(d.atencoes, 0::numeric) AS atencoes,
    COALESCE(d.pendentes_leitura, 0::bigint) AS pendentes_leitura,
        CASE
            WHEN COALESCE(d.criticos, 0::numeric) > 0::numeric OR COALESCE(p.pagamentos_pendencia, 0::bigint) > 0 THEN 'critico'::text
            WHEN COALESCE(d.atencoes, 0::numeric) > 0::numeric OR COALESCE(d.pendentes_leitura, 0::bigint) > 0 THEN 'atencao'::text
            ELSE 'normal'::text
        END AS risco,
    COALESCE(d.total_despesas, 0::numeric) AS total_despesas,
    COALESCE(d.total_pago_despesas, 0::numeric) AS total_pago,
    COALESCE(a.adiantado, 0::numeric) AS total_adiantado,
    p.ultimo_pagamento,
    COALESCE(p.pagamentos_pendencia, 0::bigint) AS pagamentos_pendencia,
    r.titular,
    r.pix_tipo,
    r.pix_chave,
    r.banco,
    r.agencia,
    r.conta,
    COALESCE(a.glosas, 0::numeric) AS divergencia,
    COALESCE(f.valor, 10000::numeric) AS fundo
   FROM d
     FULL JOIN a ON a.prestador = d.prestador
     LEFT JOIN p ON p.prestador = COALESCE(d.prestador, a.prestador)
     LEFT JOIN r ON r.nome = COALESCE(d.prestador, a.prestador)
     LEFT JOIN obras_fundo_prestador f ON f.prestador = COALESCE(d.prestador, a.prestador);
