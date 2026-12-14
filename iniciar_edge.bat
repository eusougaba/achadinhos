@echo off
rem Abre o Edge com um perfil proprio do Achadoteca e a porta 9222 para a rotina automatica.
rem Na primeira vez, entre voce mesmo no Mercado Livre (afiliados) nesse perfil. A rotina nunca digita senha.
rem Abre minimizado, para nao tirar a tela de quem esta usando o PC. Se ja estiver aberto, nao faz nada.
netstat -ano | findstr /c:"127.0.0.1:9222" | findstr /c:"LISTENING" >nul && exit /b 0
start "" /min "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" --remote-debugging-port=9222 --user-data-dir="%USERPROFILE%\achadoteca-edge" https://www.mercadolivre.com.br/afiliados/hub
