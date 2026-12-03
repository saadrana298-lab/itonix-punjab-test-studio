@echo off
cd /d "%~dp0"
set "PYTHON_CMD=py -3"
py -3 --version >nul 2>&1 || set "PYTHON_CMD=python"
%PYTHON_CMD% --version >nul 2>&1 || (echo Python 3 required & pause & exit /b 1)
set "PYTHONPATH=%CD%\src"
%PYTHON_CMD% -c "from punjab_test_studio.core import generate_paper,paper_text,key_text; from pathlib import Path; p=generate_paper('9','Mathematics',mcq_count=5,short_count=2,long_count=1); d=Path('DEMO_OUTPUT'); d.mkdir(exist_ok=True); (d/'Sample_Class9_Mathematics_Paper.txt').write_text(paper_text(p),encoding='utf-8'); (d/'Sample_Class9_Mathematics_Answer_Key.txt').write_text(key_text(p),encoding='utf-8'); print('Paper generated successfully in DEMO_OUTPUT')"
pause
