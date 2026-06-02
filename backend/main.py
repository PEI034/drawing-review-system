"""FastAPI backend for 图纸自动化审核平台."""
import io
import os
import time
import uuid
from datetime import datetime
from typing import Dict, Any
from pathlib import Path

from fastapi import FastAPI, File, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles

from parser.pdf_parser import parse_drawing_pdf, parse_drawing_dwg
from parser.bom_parser import parse_bom
from parser.req_parser import parse_req_excel, parse_req_pdf
from parser.sample_parser import parse_sample
from audit_engine import run_audit, ALL_RULES


app = FastAPI(title="图纸自动化审核系统", version="2.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Serve frontend static files
FRONTEND_DIR = Path(__file__).resolve().parent.parent
FRONTEND_HTML = FRONTEND_DIR / "图纸自动化审核平台.html"

if FRONTEND_HTML.exists():
    @app.get("/")
    async def serve_frontend():
        return FileResponse(str(FRONTEND_HTML))


def _guess_ext(filename: str) -> str:
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


@app.post("/audit")
async def audit_endpoint(
    drawing: UploadFile = File(...),
    bom: UploadFile = File(...),
    req: UploadFile = File(...),
    sample: UploadFile = File(...),
) -> JSONResponse:
    start = time.time()

    # Read file bytes
    drawing_bytes = await drawing.read()
    bom_bytes = await bom.read()
    req_bytes = await req.read()
    sample_bytes = await sample.read()

    drawing_filename = drawing.filename or ""
    bom_filename = bom.filename or ""
    req_filename = req.filename or ""
    sample_filename = sample.filename or ""

    # Parse each file
    drawing_ext = _guess_ext(drawing_filename)
    if drawing_ext == "pdf":
        drawing_data = parse_drawing_pdf(drawing_bytes)
    elif drawing_ext == "dwg":
        drawing_data = parse_drawing_dwg(drawing_bytes)
    else:
        drawing_data = {"error": f"不支持的工程图纸格式: {drawing_ext}"}

    bom_data = parse_bom(bom_bytes, bom_filename)

    req_ext = _guess_ext(req_filename)
    if req_ext in ("xlsx", "xls"):
        req_data = parse_req_excel(req_bytes, req_filename)
    elif req_ext == "pdf":
        req_data = parse_req_pdf(req_bytes, req_filename)
    else:
        req_data = {"error": f"不支持的需求评审表格式: {req_ext}"}

    sample_data = parse_sample(sample_bytes, drawing_data.get("产品型号") or "")

    # Run audit
    audit_result = run_audit(drawing_data, bom_data, req_data, sample_data)

    elapsed = time.time() - start
    audit_id = f"AUDIT-{uuid.uuid4().hex[:8].upper()}"

    response = {
        "id": audit_id,
        "code": drawing_data.get("产品编码") or bom_data.get("产品编码") or "",
        "model": drawing_data.get("产品型号") or bom_data.get("产品型号") or "",
        "drawingNo": drawing_data.get("图号") or bom_data.get("BOM序列号") or "",
        "customer": req_data.get("客户名称") or "",
        "qty": req_data.get("需求数量") or 0,
        "result": audit_result["result"],
        "score": audit_result["score"],
        "total": audit_result["total"],
        "warnings": audit_result["warnings"],
        "failures": audit_result["failures"],
        "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "duration": f"{elapsed:.1f}秒",
        "checks": audit_result["checks"],
        "_debug": {
            "drawing": {k: v for k, v in drawing_data.items() if k != "raw_text"},
            "bom": {k: v for k, v in bom_data.items() if k != "raw_text"},
            "req": {k: v for k, v in req_data.items() if k != "raw_text"},
            "sample": {k: v for k, v in sample_data.items() if k != "raw_row"},
        },
    }

    return JSONResponse(content=response)


@app.get("/health")
async def health():
    return {"status": "ok", "version": "2.0"}


@app.post("/debug-parse")
async def debug_parse(
    drawing: UploadFile = File(None),
    bom: UploadFile = File(None),
    req: UploadFile = File(None),
    sample: UploadFile = File(None),
) -> JSONResponse:
    """Debug endpoint: show raw extracted text from uploaded files."""
    result = {}

    if drawing and drawing.filename:
        drawing_bytes = await drawing.read()
        ext = _guess_ext(drawing.filename)
        if ext == "pdf":
            import fitz
            doc = fitz.open(stream=drawing_bytes, filetype="pdf")
            text = doc[0].get_text() if doc.page_count > 0 else ""
            doc.close()
            result["drawing"] = {
                "filename": drawing.filename,
                "raw_text_preview": text[:2000],
                "lines": text.split("\n")[:50],
            }
        else:
            result["drawing"] = {"filename": drawing.filename, "error": f"unsupported: {ext}"}

    if bom and bom.filename:
        from openpyxl import load_workbook
        bom_bytes = await bom.read()
        wb = load_workbook(bom_bytes, data_only=True)
        ws = wb.active
        rows = []
        for row in ws.iter_rows(values_only=True):
            rows.append([str(c) if c is not None else "" for c in row])
        result["bom"] = {"filename": bom.filename, "rows": rows[:30]}

    if req and req.filename:
        req_bytes = await req.read()
        ext = _guess_ext(req.filename)
        if ext in ("xlsx", "xls"):
            from openpyxl import load_workbook
            wb = load_workbook(req_bytes, data_only=True)
            ws = wb.active
            rows = []
            for row in ws.iter_rows(values_only=True):
                rows.append([str(c) if c is not None else "" for c in row])
            result["req"] = {"filename": req.filename, "rows": rows[:30]}
        elif ext == "pdf":
            import fitz
            doc = fitz.open(stream=req_bytes, filetype="pdf")
            text = ""
            for page in doc:
                text += page.get_text()
            doc.close()
            result["req"] = {"filename": req.filename, "raw_text_preview": text[:2000]}

    if sample and sample.filename:
        from openpyxl import load_workbook
        sample_bytes = await sample.read()
        wb = load_workbook(sample_bytes, data_only=True)
        ws = wb.active
        rows = []
        for row in ws.iter_rows(values_only=True):
            rows.append([str(c) if c is not None else "" for c in row])
        result["sample"] = {"filename": sample.filename, "rows": rows[:30]}

    return JSONResponse(content=result)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)