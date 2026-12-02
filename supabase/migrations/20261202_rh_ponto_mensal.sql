-- Faltas e Atrasos · histórico mês a mês (espelho de ponto do AbsisRH, um registro por competência).
-- Alimenta a tela "Mês a mês e acumulado do ano" (portal-esposende-login/faltas-atrasos/mensal.html).
-- totais = números do mês (faltas, atrasos, atestados, afastados, banco, absenteísmo);
-- dados_gz = colaboradores do mês (JSON em gzip+base64; sem CPF). O PDF original fica no bucket rh-espelhos (pdf_path).
-- Competência = mês de fechamento do ponto no AbsisRH (ex.: '2026-10' = OUT/2026 = 21/09 a 20/10).
create table if not exists public.rh_ponto_mensal (
  tenant_id text not null default 'esposende',
  competencia text not null check (competencia ~ '^\d{4}-(0[1-9]|1[0-2])$'),
  rotulo text not null,
  periodo_ini date not null,
  periodo_fim date not null,
  arquivo text not null,
  pdf_path text,
  paginas integer not null default 0,
  pessoas integer not null,
  totais jsonb not null,
  dados_gz text not null,
  regra text not null,
  enviado_por uuid default auth.uid(),
  enviado_por_email text default (auth.jwt() ->> 'email'),
  enviado_em timestamptz not null default now(),
  primary key (tenant_id, competencia)
);
comment on table public.rh_ponto_mensal is 'Faltas e Atrasos — espelho de ponto AbsisRH resumido por competência (mês a mês e acumulado do ano); leitura/gravação só portal_pode(''rh'').';

alter table public.rh_ponto_mensal enable row level security;
drop policy if exists rh_ponto_mensal_rh_all on public.rh_ponto_mensal;
create policy rh_ponto_mensal_rh_all on public.rh_ponto_mensal
  for all to authenticated
  using (tenant_id = 'esposende' and (select public.portal_pode('rh')))
  with check (tenant_id = 'esposende' and (select public.portal_pode('rh')));

create or replace function public.rh_ponto_mensal_carimbo()
returns trigger language plpgsql set search_path = '' as $$
begin
  if auth.uid() is not null then
    new.enviado_por := auth.uid();
    new.enviado_por_email := auth.jwt() ->> 'email';
  end if;
  new.enviado_em := now();
  return new;
end $$;
drop trigger if exists rh_ponto_mensal_carimbo on public.rh_ponto_mensal;
create trigger rh_ponto_mensal_carimbo before insert or update on public.rh_ponto_mensal
  for each row execute function public.rh_ponto_mensal_carimbo();

revoke all on public.rh_ponto_mensal from anon;
grant select, insert, update, delete on public.rh_ponto_mensal to authenticated;
