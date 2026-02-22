@echo off
chcp 65001 >nul
title Iniciando Erome Bot Panel...
color 0A

echo =======================================================
echo          BEM-VINDO AO PAINEL EROME BOT WEB
echo =======================================================
echo.
echo [1/3] Verificando e instalando a biblioteca virtual do Python...
echo.

IF NOT EXIST "venv" (
    echo Criando novo ambiente virtual (venv)...
    python -m venv venv
    if errorlevel 1 (
        echo ERRO: Python nao encontrado. Instale Python em https://www.python.org/downloads/
        pause
        exit /b 1
    )
)

echo Ativando ambiente virtual...
call venv\Scripts\activate.bat
if errorlevel 1 (
    echo ERRO: Falha ao ativar ambiente virtual
    pause
    exit /b 1
)

echo.
echo [2/3] Verificando instalacao de pacotes e dependencias...
echo Isso pode demorar um pouco na primeira vez.
if exist "requirements.txt" (
    pip install -r requirements.txt --quiet
    echo Dependencias OK!
) else (
    echo AVISO: requirements.txt nao encontrado
)
echo.

echo [3/3] Iniciando o servidor web no painel local...
echo O site devera abrir automaticamente. Se nao abrir, acesse: http://127.0.0.1:8080

if exist "panel.py" (
    start http://127.0.0.1:8080
    echo.
    echo =======================================================
    echo Pressione CTRL+C quando quiser fechar/desligar o SERVIDOR
    echo =======================================================
    python panel.py
) else (
    echo ERRO: Arquivo panel.py nao encontrado neste diretorio
    echo Certifique-se de que panel.py existe no mesmo local deste arquivo .bat
    pause
    exit /b 1
)

pause