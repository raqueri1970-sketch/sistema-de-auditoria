@echo off
title Minerador Meta Ads - DROP ESCALANDO v5.0
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
  echo Python nao encontrado. Instale em https://www.python.org ^(marque "Add to PATH"^).
  pause
  exit /b
)

rem ---- modo automatico (Agendador do Windows): coleta inteligente sem menu ----
if /i "%~1"=="auto" (
  python minerador_meta_ads.py --agente --sem-painel >> minerador_auto.log 2>&1
  exit /b
)
if /i "%~1"=="radar" (
  python minerador_meta_ads.py --so-radar >> minerador_auto.log 2>&1
  exit /b
)

echo Verificando dependencias...
python -m pip install --quiet --upgrade playwright openpyxl pillow certifi
python -c "import playwright" >nul 2>nul || (echo Falha ao instalar playwright & pause & exit /b)
python -m playwright install chromium >nul 2>nul

:menu
cls
echo ==========================================================
echo     MINERADOR META ADS - DROP ESCALANDO  v5.0
echo ==========================================================
echo  Acha produtos de dropshipping ESCALANDO anuncios nos EUA:
echo  mesmo anunciante, mesmo produto, anuncios ativos crescendo.
echo ----------------------------------------------------------
echo   [A] COLETA INTELIGENTE (agente escolhe buscas + monitora)
echo   [N] RADAR DE NOVIDADES agora (Coreia, EUA, Europa, feiras)
echo   [P] Atualizar PAINEL com a inteligencia (sem minerar)
echo   [B] ROBO AUTONOMO (3 coletas/dia + radar 48h, fica aberto)
echo   [G] AGENDAR no Windows (3 coletas/dia pelo Agendador)
echo   [H] Importar historico ja minerado para a memoria
echo ----------------------------------------------------------
echo   [1] Minerar por PALAVRA-CHAVE (~60-90 min)
echo   [2] Teste rapido (3 buscas)
echo   [3] Buscar UMA palavra-chave
echo   [4] CONFIGURAR (1a vez: login Facebook + copycat.ads)
echo   [5] Editar lista de palavras-chave
echo   [6] Abrir planilha do ultimo resultado
echo   [7] Minerar por DOR + sem palavra-chave (~2-3 h)
echo   [8] Editar lista de DORES
echo   [9] Abrir PAINEL (dashboard - mostra a mineracao ao vivo)
echo   [R] Abrir RELATORIO PDF (fotos + links)
echo   [0] Sair
echo ==========================================================
echo  Toda mineracao alimenta a memoria do agente (minerador_inteligencia.db).
echo.
set "OP="
set /p OP=Escolha:

if /i "%OP%"=="A" python minerador_meta_ads.py --agente & pause & goto menu
if /i "%OP%"=="N" python minerador_meta_ads.py --so-radar & start "" painel_minerador.html & pause & goto menu
if /i "%OP%"=="P" python minerador_meta_ads.py --painel-intel & start "" painel_minerador.html & goto menu
if /i "%OP%"=="B" python minerador_meta_ads.py --robo & pause & goto menu
if /i "%OP%"=="G" python minerador_meta_ads.py --agendar & pause & goto menu
if /i "%OP%"=="H" python minerador_meta_ads.py --importar-historico & pause & goto menu
if "%OP%"=="1" python minerador_meta_ads.py & pause & goto menu
if "%OP%"=="2" python minerador_meta_ads.py --teste & pause & goto menu
if "%OP%"=="3" goto uma
if "%OP%"=="4" python minerador_meta_ads.py --configurar & pause & goto menu
if "%OP%"=="5" (
  if not exist keywords_meta.txt python -c "import minerador_meta_ads as m; m.carregar_keywords()"
  notepad keywords_meta.txt
  goto menu
)
if "%OP%"=="6" (
  if exist meta_ads_ranking.xlsx (start "" meta_ads_ranking.xlsx) else (echo Ainda nao ha resultado. & pause)
  goto menu
)
if "%OP%"=="7" python minerador_meta_ads.py --dores --geral --max-anunciantes 60 & pause & goto menu
if "%OP%"=="8" (
  if not exist dores_meta.txt python -c "import minerador_meta_ads as m; m.carregar_dores()"
  notepad dores_meta.txt
  goto menu
)
if "%OP%"=="9" (
  if not exist painel_minerador.html python minerador_meta_ads.py --painel-intel
  start "" painel_minerador.html
  goto menu
)
if /i "%OP%"=="R" (
  if exist relatorio_minerador.pdf (start "" relatorio_minerador.pdf) else (echo Ainda nao ha relatorio. & pause)
  goto menu
)
if "%OP%"=="0" exit /b
goto menu

:uma
set "KW="
set "PAIS="
set /p KW=Palavra-chave (ex: posture corrector):
set /p PAIS=Pais (US, MX, ES) [US]:
if "%PAIS%"=="" set "PAIS=US"
python minerador_meta_ads.py --keyword "%KW%" --pais %PAIS%
pause
goto menu
