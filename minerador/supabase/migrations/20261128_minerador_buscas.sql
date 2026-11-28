-- Lista de buscas do minerador (dor/item), editada pelo painel do PC e pelo app; o minerador le as ATIVAS ao rodar.
create table if not exists minerador.buscas (
  id bigserial primary key,
  termo text not null check (length(btrim(termo)) between 1 and 120),
  pais text not null default 'US' check (pais ~ '^[A-Z]{2}$'),
  dor text not null check (length(btrim(dor)) between 1 and 120),
  ativo boolean not null default true,
  criado_em timestamptz not null default now()
);
create unique index if not exists buscas_termo_pais on minerador.buscas (lower(termo), pais);
alter table minerador.buscas enable row level security;
grant all on minerador.buscas to service_role;
grant all on sequence minerador.buscas_id_seq to service_role;

create or replace function public.minerador_buscas() returns jsonb language sql security definer set search_path = '' as $$
  select coalesce(jsonb_agg(jsonb_build_object('id', id, 'termo', termo, 'pais', pais, 'dor', dor, 'ativo', ativo)
                            order by dor, termo), '[]'::jsonb) from minerador.buscas;
$$;

-- p_op: add {termo,pais,dor} | ativo {ids[],ativo} | del {ids[]} | dor {ids[],dor}
create or replace function public.minerador_buscas_editar(p_op text, p_dados jsonb) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare ids bigint[];
begin
  ids := array(select jsonb_array_elements_text(coalesce(p_dados->'ids', '[]'::jsonb))::bigint);
  if p_op = 'add' then
    insert into minerador.buscas (termo, pais, dor)
    values (btrim(p_dados->>'termo'), upper(coalesce(nullif(btrim(p_dados->>'pais'), ''), 'US')),
            coalesce(nullif(btrim(p_dados->>'dor'), ''), btrim(p_dados->>'termo')))
    on conflict (lower(termo), pais) do update set ativo = true, dor = excluded.dor;
  elsif p_op = 'ativo' then
    update minerador.buscas set ativo = coalesce((p_dados->>'ativo')::boolean, true) where id = any(ids);
  elsif p_op = 'del' then
    delete from minerador.buscas where id = any(ids);
  elsif p_op = 'dor' then
    update minerador.buscas set dor = btrim(p_dados->>'dor') where id = any(ids) and length(btrim(p_dados->>'dor')) > 0;
  else
    raise exception 'operacao invalida';
  end if;
  return public.minerador_buscas();
end $$;

revoke all on function public.minerador_buscas() from public, anon, authenticated;
revoke all on function public.minerador_buscas_editar(text, jsonb) from public, anon, authenticated;
grant execute on function public.minerador_buscas() to service_role;
grant execute on function public.minerador_buscas_editar(text, jsonb) to service_role;

-- carga inicial = dores_meta.txt do PC em 28/11/2026
insert into minerador.buscas (termo, pais, dor) values
('hair loss','US','Queda de cabelo / calvicie'),
('thinning hair','US','Queda de cabelo / calvicie'),
('hair growth','US','Queda de cabelo / calvicie'),
('wrinkles','US','Envelhecimento / rugas'),
('anti aging','US','Envelhecimento / rugas'),
('sagging skin','US','Envelhecimento / rugas'),
('double chin','US','Flacidez / papada'),
('neck firming','US','Flacidez / papada'),
('dark spots','US','Manchas / acne'),
('acne','US','Manchas / acne'),
('hyperpigmentation','US','Manchas / acne'),
('dark circles','US','Olheiras / bolsas nos olhos'),
('under eye bags','US','Olheiras / bolsas nos olhos'),
('cellulite','US','Celulite / estrias'),
('stretch marks','US','Celulite / estrias'),
('belly fat','US','Gordura / barriga'),
('weight loss','US','Gordura / barriga'),
('bloating','US','Inchaco / retencao'),
('lymphatic drainage','US','Inchaco / retencao'),
('swollen legs','US','Inchaco / retencao'),
('varicose veins','US','Varizes / circulacao'),
('poor circulation','US','Varizes / circulacao'),
('back pain relief','US','Dor nas costas'),
('lower back pain','US','Dor nas costas'),
('neck pain','US','Dor no pescoco / postura'),
('posture corrector','US','Dor no pescoco / postura'),
('knee pain','US','Dor no joelho / articulacoes'),
('joint pain','US','Dor no joelho / articulacoes'),
('plantar fasciitis','US','Dor nos pes / fascite'),
('foot pain','US','Dor nos pes / fascite'),
('neuropathy','US','Neuropatia / formigamento'),
('sciatica relief','US','Ciatica'),
('bunion corrector','US','Joanete / calos'),
('migraine relief','US','Dor de cabeca / enxaqueca'),
('headache relief','US','Dor de cabeca / enxaqueca'),
('tinnitus relief','US','Zumbido no ouvido'),
('insomnia','US','Insonia / sono'),
('sleep better','US','Insonia / sono'),
('snoring','US','Ronco / apneia'),
('sleep apnea','US','Ronco / apneia'),
('anxiety relief','US','Ansiedade / estresse'),
('stress relief','US','Ansiedade / estresse'),
('menopause relief','US','Menopausa'),
('hot flashes','US','Menopausa'),
('period cramps','US','Colica menstrual'),
('bladder leakage','US','Incontinencia urinaria'),
('nail fungus','US','Fungo de unha'),
('teeth whitening','US','Dentes amarelos'),
('reading glasses','US','Visao / oculos'),
('dog joint pain','US','Dor / coceira em pets'),
('dog itching','US','Dor / coceira em pets')
on conflict do nothing;
