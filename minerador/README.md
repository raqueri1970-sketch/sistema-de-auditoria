# Minerador Meta Ads — DROP ESCALANDO (v5)

Acha produtos físicos de **saúde e beleza** anunciados por **prováveis dropshippers** que estão **escalando anúncios nos EUA**
(Biblioteca de Anúncios pública da Meta, navegação automatizada — sem API da Meta). Não estima vendas, faturamento ou ROAS:
o indicador é o **comportamento publicitário** (crescimento dos anúncios ativos do mesmo produto pelo mesmo anunciante).

Responde a 3 perguntas para cada produto:
1. **Há sinais fortes de dropshipping?** → *Dropshipping Score* (0–100) com cobertura das evidências e grau de confiança.
2. **O produto está escalando anúncios?** → *Scale Score* (0–100) medido entre leituras completas (24 h, 3, 7, 14 e 30 dias).
3. **Existe equivalente no AliExpress?** → até 3 fornecedores com link direto do item (complementar: não achar não rebaixa).

## Peças
| Peça | Arquivo |
|---|---|
| Robô (Python + Playwright) e menu | `minerador_meta_ads.py` + `MINERADOR_META_RODAR.bat` |
| Agente de inteligência (memória SQLite, scores, classificações, aprendizado de palavras-chave, auditoria) | `mm_agente.py` → `minerador_inteligencia.db` |
| Base de conhecimento (subnichos, tecnologias, dores, exclusões, EN→ES) | `mm_texto.py` |
| Análise da loja (Shopify, catálogo, prazo de envio, foto/nome real do produto) | `mm_loja.py` |
| Fornecedores no AliExpress (navegador, sem login) | `mm_aliexpress.py` |
| Radar Internacional de Novidades (48 h) | `mm_radar.py` |
| Dados das áreas de inteligência do painel | `mm_painel.py` |
| Painel HTML (clássico + 12 áreas de inteligência) | `painel_template.html` → `painel_minerador.html` |
| Testes das regras | `testes/test_agente.py` (`python -m unittest discover -s testes`) |
| App de celular / nuvem (inalterados) | `index.html`, `gerar_pwa.py`, `supabase/` |

## Menu (`MINERADOR_META_RODAR.bat`)
- **[A] Coleta inteligente** — o agente escolhe as buscas (70% as que mais renderam, ~30% exploração de palavras/subnichos novos,
  ≥ 20% em espanhol), relê os anunciantes já identificados (monitoramento), analisa lojas, pesquisa fornecedores, audita e atualiza o painel.
- **[N] Radar de Novidades** — Coreia, EUA, Europa, lojas de referência, fabricantes e feiras; vira palavras-chave para o Meta Ads.
- **[P] Atualizar painel** · **[B] Robô autônomo** (fica aberto: 3 coletas/dia + radar 48 h) · **[G] Agendar no Windows**
  (3 tarefas diárias que chamam `MINERADOR_META_RODAR.bat auto`) · **[H] Importar histórico** (rodadas já mineradas).
- Opções antigas [1]–[9] e [R] continuam iguais — e agora também alimentam a memória do agente.

Horários e limites: `agenda_minerador.json` (criado na 1ª execução):
`{"coletas": ["07:40","13:40","19:40"], "radar_horas": 48, "max_buscas": 30, "max_monitor": 40, "max_anunciantes": 40, "max_fornecedores": 10}`.

## Classificações
| Classe | Regra |
|---|---|
| **DROP EXPLODINDO** | ≥ 50 anúncios ativos (mesmo produto e anunciante), DS ≥ 75, SS ≥ 90, alta ≥ 25% em ~3 dias |
| **DROP ESCALANDO** | ≥ 50 anúncios, DS ≥ 75, SS ≥ 80, crescimento consistente medido |
| DROP ESTÁVEL / DROP DESACELERANDO / SINAIS DE SATURAÇÃO | drop qualificado sem alta, com queda recente, ou com queda consistente / desativações |
| **RADAR DE EXPLOSÃO** | 10–49 anúncios crescendo rápido (≥ 30% e ≥ 5 anúncios) — promovido automaticamente ao atingir o critério |
| ESCALANDO – DROPSHIPPING NÃO CONFIRMADO | escala medida, mas DS < 75 ou sem evidências suficientes |
| HISTÓRICO INSUFICIENTE | ainda não há 2 leituras completas do anunciante com ≥ 20 h de intervalo |
| MARCA FAMOSA (INSPIRAÇÃO) | referência de tendência, nunca oportunidade de revenda |

## Confiabilidade
- Leitura **completa** = lidos ≥ 85% do total que a Meta informa. Só leituras completas entram nas comparações.
- Falha, bloqueio ou verificação da Meta **nunca** vira "anúncio desativado"; ausência de resultado não é ausência de anúncio.
  Diante de verificação de segurança o robô pausa/encerra (não contorna).
- Deduplicação por ID do anúncio; rodadas refeitas (`--refazer`) não são importadas duas vezes (impressão digital dos IDs).
- Informação indisponível não penaliza o score: aparece como **cobertura** menor; nenhum sinal isolado basta (DS ≥ 75 exige 3 sinais fortes).
- A cada coleta: amostra dos 10 primeiros resultados reaberta na Biblioteca da Meta, validação de links de lojas e do AliExpress,
  checagens de consistência. Tudo fica na aba **AUDITORIA E CONFIABILIDADE**.

## Linha de comando
`--agente`, `--radar`, `--so-radar`, `--robo`, `--agendar`, `--desagendar`, `--importar-historico`, `--painel-intel`,
`--max-buscas 30`, `--max-monitor 40`, `--max-fornecedores 10`, `--max-lojas 60`, além das opções antigas
(`--teste`, `--keyword`, `--dores`, `--geral`, `--min-anuncios 50`, `--max-dias 30`, `--max-anunciantes`, `--headless`, `--json`, `--refazer`).

## Chave de acesso (app do celular)
O PC lê a chave em `minerador_chave.txt` (fora do git). O banco guarda só o hash.
