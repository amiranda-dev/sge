@echo off
REM ==========================================================================
REM  Envia os lembretes de devolucao e os avisos de atraso (rodar 1 vez por dia).
REM  Agendar no Windows: Agendador de Tarefas > Criar Tarefa Basica >
REM    Diariamente, 07:00 > Iniciar um programa > este arquivo (lembretes.bat).
REM  As variaveis EMAIL_HOST_USER e EMAIL_HOST_PASSWORD precisam estar definidas
REM  nas variaveis de ambiente do Windows (nao coloque a senha aqui).
REM ==========================================================================
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" manage.py enviar_lembretes >> lembretes.log 2>&1
) else (
    python manage.py enviar_lembretes >> lembretes.log 2>&1
)
