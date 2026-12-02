# Faltas e Atrasos — mês a mês e acumulado do ano

Tela **📅 Mês a mês e ano** do módulo Faltas e Atrasos do Portal (`portal-esposende-login/faltas-atrasos/`):
faltas, atrasos/saídas antecipadas, atestados e afastados por mês e acumulado do ano, com campo para
carregar o espelho de ponto (PDF "PONTOS <MÊS> <ANO>" do AbsisRH) todo mês.

- `mensal.html` e `ponto-mensal-core.js` → vão para `portal-esposende-login/faltas-atrasos/`.
- `portal-esposende-login.patch` → commit completo para o Portal (as 2 telas novas, botão e trava de período
  no `faltas-atrasos/index.html`, `?v=` do `faltas-atrasos-patch.js` e a documentação em
  `skills-esposende/rh-folha.md`). Aplicar no repositório do Portal:
  `git am rh-auditoria/faltas-mensal/portal-esposende-login.patch`
- Base: tabela `rh_ponto_mensal` (migration `supabase/migrations/20261202_rh_ponto_mensal.sql`, já aplicada
  em 02/12/2026), RLS `portal_pode('rh')`, sem CPF. PDF original no bucket privado `rh-espelhos`.
- Regras e conferência: ver comentário no topo de `ponto-mensal-core.js` e `skills-esposende/rh-folha.md` (fa-v34).
