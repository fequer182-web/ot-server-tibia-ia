@echo off
cd /d "%~dp0"
echo Reiniciando TODOS os Crome para o Nivel 1 (0 XP) no templo e iniciando SEM meta de nivel...
start "" cmd /k python "%~dp0laboratorio50\run.py" --unlimited --no-level-goal --reset-level1 --tibinha "Crome Novo 001"
