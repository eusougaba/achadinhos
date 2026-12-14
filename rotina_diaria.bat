@echo off
rem Roda a rotina do Achadoteca. O Agendador chama todo dia as 7h30 e tambem 5 minutos depois de entrar no Windows.
rem Se a rotina de hoje ja terminou, nao faz nada.
cd /d "%~dp0"
python scripts\rotina_local.py --se-faltou >> rotina_local.out 2>&1
