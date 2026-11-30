-- Classifica a divergência de duplicidade já paga como apontamento de auditoria.
CREATE OR REPLACE FUNCTION public.obras_duplicidade_decidir(p_comp uuid, p_aprovar boolean, p_observacao text DEFAULT NULL::text, p_glosar boolean DEFAULT false)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public'
AS $function$
declare
  c record; v_quem text := public.obras_usuario_nome(); v_obs text; v_acao text; v_glosa numeric := 0; v_ad uuid;
  v_regras text[] := array['duplicidade_autenticacao', 'duplicidade_valor_data_fornecedor', 'arquivo_repetido', 'fornecedor_varias_vezes_dia'];
begin
  if not (public.obras_tem_papel('presidente') or public.obras_pode_auditar()) then
    raise exception 'Somente o Presidente ou a Controladoria decidem duplicidade.'; end if;
  select * into c from public.obras_despesas_pagamento where id = p_comp;
  if not found then raise exception 'Despesa nao encontrada.'; end if;
  v_obs := coalesce(nullif(trim(p_observacao), ''), case when p_aprovar then 'Aprovada: nao e duplicidade (gastos diferentes)' else 'Reprovada: duplicidade confirmada' end);

  if c.status = 'duplicada' then
    if p_aprovar then
      update public.obras_comprovantes
         set status = 'lancado',
             situacao_pagamento = case when situacao_pagamento in ('pago', 'recusado') then situacao_pagamento else 'a_pagar' end,
             dup_decisao = 'aprovada', dup_decidido_por = v_quem, dup_decidido_em = now(), dup_obs = v_obs, updated_at = now()
       where id = p_comp;
      v_acao := 'Aprovada: passou a SOMAR no total (' || to_char(c.valor, 'FM999G999G990D00') || ').';
    else
      if p_glosar and c.situacao_pagamento = 'pago' and c.prestador is not null then
        v_glosa := c.valor;
      end if;
      update public.obras_comprovantes
         set dup_decisao = case when v_glosa > 0 then 'glosada' else 'reprovada' end,
             dup_decidido_por = v_quem, dup_decidido_em = now(), dup_obs = v_obs, updated_at = now()
       where id = p_comp;
      v_acao := 'Reprovada: continua FORA do total (nao estava somada).';
    end if;
  elsif c.status = 'lancado' then
    if p_aprovar then
      update public.obras_comprovantes set dup_decisao = 'aprovada', dup_decidido_por = v_quem, dup_decidido_em = now(), dup_obs = v_obs, updated_at = now()
       where id = p_comp;
      v_acao := 'Aprovada: continua SOMADA no total.';
    else
      if c.valor_reservado > 0 then raise exception 'Esta despesa esta num pagamento aprovado aguardando; cancele o pagamento antes.'; end if;
      if p_glosar and c.valor_pago > 0 and c.prestador is not null then v_glosa := c.valor_pago; end if;
      update public.obras_comprovantes
         set status = 'duplicada',
             descricao = left('Duplicidade confirmada por ' || coalesce(v_quem, '?') || ' em ' || to_char(now() at time zone 'America/Sao_Paulo', 'DD/MM/YYYY') || ' - nao somado. ' || coalesce(descricao, ''), 2000),
             dup_decisao = case when v_glosa > 0 then 'glosada' else 'reprovada' end,
             dup_decidido_por = v_quem, dup_decidido_em = now(), dup_obs = v_obs, updated_at = now()
       where id = p_comp;
      v_acao := 'Reprovada: SAIU do total (' || to_char(c.valor, 'FM999G999G990D00') || ') e o a pagar foi recalculado.';
    end if;
  else
    raise exception 'Esta despesa nao e lancamento nem duplicada (status %).', c.status;
  end if;

  update public.obras_auditoria_achados
     set resolvido = true, resolvido_por = (select auth.uid()), resolvido_por_nome = v_quem, resolvido_em = now(), observacao = v_obs, atualizado_em = now()
   where not resolvido and regra = any(v_regras) and (comprovante_id = p_comp or relacionado_id = p_comp);

  if v_glosa > 0 then
    insert into public.obras_adiantamentos (prestador, valor, data, observacao, registrado_por, tipo)
    values (c.prestador, v_glosa, (now() at time zone 'America/Sao_Paulo')::date,
            left(concat('Apontamento de duplicidade já paga · ', c.fornecedor, ' · ', to_char(c.data_despesa, 'DD/MM/YYYY')), 500), v_quem, 'glosa')
    returning id into v_ad;
    v_acao := v_acao || ' Duplicidade já paga. Valor registrado como apontamento de auditoria.';
  end if;

  perform public.obras_pag_evento(null, p_comp, c.prestador, case when p_aprovar then 'DUPLICIDADE_APROVADA' else 'DUPLICIDADE_REPROVADA' end, v_quem,
    jsonb_build_object('valor', c.valor, 'estava_somada', c.status = 'lancado', 'glosa', v_glosa, 'adiantamento_id', v_ad, 'observacao', v_obs));
  return jsonb_build_object('acao', v_acao, 'estava_somada', c.status = 'lancado', 'valor', c.valor, 'glosa', v_glosa);
end $function$;
