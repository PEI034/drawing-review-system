@echo off
echo ========================================
echo   Python 环境检查
echo ========================================

where python 2>nul
if %errorlevel% neq 0 (
    echo [ERROR] Python 未找到，请安装 Python 3.8+
    pause
    exit /b 1
)

python --version
echo.

echo 安装依赖包...
pip install fastapi uvicorn python-multipart openpyxl PyMuPDF

echo.
echo 检查包...
python -c "import fastapi; print('[OK] fastapi')" || echo "[FAIL] fastapi"
python -c "import uvicorn; print('[OK] uvicorn')" || echo "[FAIL] uvicorn"
python -c "import openpyxl; print('[OK] openpyxl')" || echo "[FAIL] openpyxl"
python -c "import fitz; print('[OK] PyMuPDF')" || echo "[FAIL] PyMuPDF"

echo.
echo ========================================
echo   启动后端服务
echo ========================================
echo 运行: python -m uvicorn main:app --reload --port 8000
echo.
pause