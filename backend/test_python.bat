@echo off
cd /d "D:\claude code plugin file\11\backend"
python --version
python -c "import fastapi; print('fastapi ok')"
python -c "import openpyxl; print('openpyxl ok')"
python -c "import fitz; print('PyMuPDF ok')"
pause