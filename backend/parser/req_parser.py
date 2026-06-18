# -*- coding: utf-8 -*-
"""Parse requirement review Excel/PDF to extract review sheet info."""
import re
import os
import subprocess
import tempfile
from io import BytesIO
from typing import Dict, Any
from openpyxl import load_workbook


# ── Shared regex patterns ────────────────────────────────────────────────────

_RE_CM = re.compile(r'CM\s*\d+', re.IGNORECASE)
_RE_DDC = re.compile(r'DDC\s*\d+', re.IGNORECASE)
_RE_DDP_MODEL = re.compile(r'DDP[A-Z0-9]+')
_RE_C04C = re.compile(r'C04C\w+', re.IGNORECASE)
# Standalone DP + 3-4 digits (not inside DDP... prefix)
_RE_DP = re.compile(r'(?<!D)DP\s*(\d{3,4})(?!\d)', re.IGNORECASE)
# Quantity: flexible OCR format
_RE_QTY = re.compile(r'(?:需求数量|数量|需求)[：:.。\s]*[\[|（(]?(\d{3,6})\s*(?:个|PCS|只)?')
# General number fallback (3-6 digits near 数量 label)
_RE_QTY_FALLBACK = re.compile(r'(?:数量|需求)[^0-9]{1,10}(\d{3,6})')
# Date
_RE_DATE = re.compile(r'(\d{4}[-年]\d{1,2}[-月]\d{1,2})')
CUSTOMER_KW = [
    '上海旦迪', '深圳华信', '北京北斗', '杭州中科',
    '成都振芯', '深迅通信', '移远通信',
]

# Keywords for identifying parameter requirements section
# Include common OCR misreads
PARAM_KW = ['电性', '结构', '线材', '连接器', '参数', '参数要求', '网数要求', '数要求']


def _empty_data() -> Dict[str, Any]:
    return {
        "评审表编号": None,
        "客户编号": None,
        "客户名称": None,
        "需求数量": None,
        "交期": None,
        "新品首产": False,
        "工作温度要求": None,
        "产品编码": None,
        "产品型号": None,
        "图号": None,
        "版本号": None,
        "图号_参数要求": None,
    }


def _normalize_ocr(text: str) -> str:
    """Remove extra spaces between CJK chars that Tesseract inserts."""
    # Remove spaces between Chinese chars: 上 海 旦 迪 -> 上海旦迪
    for _ in range(10):
        new = re.sub(r'([一-鿿])\s+([一-鿿])', r'\1\2', text)
        if new == text:
            break
        text = new
    # Clean spaces before/after punctuation
    text = re.sub(r'\s+([，。、；：\)）])', r'\1', text)
    text = re.sub(r'([（\(])\s+', r'\1', text)
    # Clean stray pipes/bars from OCR noise
    text = re.sub(r'[|│¦]', '', text)
    # Normalize colon variants
    text = text.replace('：', ':').replace('。', '.')
    return text


def _extract_dp_from_param_region(text: str) -> str | None:
    """Search for DP+3digits in/near parameter requirements lines."""
    lines = text.split('\n')
    for i, line in enumerate(lines):
        if any(kw in line for kw in PARAM_KW):
            # Check this line and adjacent lines
            for j in range(max(0, i - 1), min(len(lines), i + 3)):
                m = _RE_DP.search(lines[j])
                if m:
                    return "DP" + m.group(1)
    return None


def _extract_from_filename(data: Dict[str, Any], filename: str) -> None:
    """Populate fields from filename pattern:
    需求评审表-CM269048-C04CMA00769-DDP1568S25T4SA374.pdf
    """
    if not filename:
        return
    m = re.search(r'CM\s*(\d+)', filename, re.IGNORECASE)
    if m and not data.get("评审表编号"):
        data["评审表编号"] = "CM" + m.group(1)
    m = re.search(r'C04C\w+', filename, re.IGNORECASE)
    if m and not data.get("产品编码"):
        data["产品编码"] = m.group()
    m = re.search(r'DDP[A-Z0-9]+', filename)
    if m and not data.get("产品型号"):
        data["产品型号"] = m.group()


def _extract_from_text(data: Dict[str, Any], text: str) -> None:
    """Apply all regex extractors against the combined text."""
    if not text:
        return

    raw_text = text
    text = _normalize_ocr(text)

    # 图号_参数要求 — from param keyword region first
    if not data.get("图号_参数要求"):
        dp = _extract_dp_from_param_region(text)
        if dp:
            data["图号_参数要求"] = dp
    if not data.get("图号_参数要求"):
        m = _RE_DP.search(text)
        if m:
            data["图号_参数要求"] = "DP" + m.group(1)

    # 评审表编号
    if not data.get("评审表编号"):
        m = _RE_CM.search(text)
        if m:
            data["评审表编号"] = m.group().replace(' ', '')

    # 客户编号
    if not data.get("客户编号"):
        m = _RE_DDC.search(text)
        if m:
            data["客户编号"] = m.group().replace(' ', '')

    # 客户名称 — extract full text after "客户名称:" label
    if not data.get("客户名称"):
        m = re.search(r'客户名称\s*[:：]\s*(.+?)(?=\s+\S+\s*[:：]|\s*$)', text)
        if m:
            data["客户名称"] = m.group(1).strip()
        else:
            # Fallback: keyword matching if regex fails
            for kw in CUSTOMER_KW:
                if kw in text:
                    data["客户名称"] = kw
                    break

    # 产品型号
    if not data.get("产品型号"):
        m = _RE_DDP_MODEL.search(text)
        if m:
            data["产品型号"] = m.group()

    # 产品编码
    if not data.get("产品编码"):
        m = _RE_C04C.search(text)
        if m:
            data["产品编码"] = m.group()

    # 图号 (standalone DP\d{3}, not from product model)
    if not data.get("图号"):
        m = _RE_DP.search(text)
        if m:
            data["图号"] = "DP" + m.group(1)

    # 交期
    if not data.get("交期"):
        m = _RE_DATE.search(text)
        if m:
            data["交期"] = m.group(1)

    # 需求数量
    if not data.get("需求数量"):
        for src in [raw_text, text]:
            m = re.search(
                r'(?:需\s*求\s*数\s*量|数\s*量|需\s*求)'
                r'[^0-9]{0,15}'
                r'(\d{3,6})',
                src,
            )
            if m:
                try:
                    data["需求数量"] = int(m.group(1))
                    break
                except ValueError:
                    pass
    if not data.get("需求数量"):
        m = _RE_QTY_FALLBACK.search(text)
        if m:
            try:
                data["需求数量"] = int(m.group(1))
            except ValueError:
                pass

    # 新品首产、工作温度要求 — 暂不自动抓取，保留默认值


def _ocr_pdf_page(file_bytes: bytes) -> str:
    """Render PDF first page to image & run Tesseract OCR (LSTM engine)."""
    try:
        import fitz
    except ImportError:
        return ""

    doc = fitz.open(stream=file_bytes, filetype="pdf")
    if doc.page_count == 0:
        doc.close()
        return ""
    page = doc[0]

    # Try native text first
    native = page.get_text()
    if native.strip() and len(native.strip()) > 50:
        doc.close()
        return native

    # Render page at 300 DPI for OCR
    pix = page.get_pixmap(dpi=300)
    doc.close()

    img_path = None
    txt_path = None
    try:
        fd_img, img_path = tempfile.mkstemp(suffix='.png')
        os.close(fd_img)
        pix.save(img_path)

        fd_txt, txt_path = tempfile.mkstemp(suffix='.txt')
        os.close(fd_txt)
        base = txt_path.replace('.txt', '')

        subprocess.run(
            ['tesseract', img_path, base,
             '-l', 'chi_sim+eng', '--psm', '3', '--oem', '1'],
            capture_output=True, timeout=120,
        )

        with open(txt_path, 'rb') as f:
            raw = f.read()
        return raw.decode('utf-8', errors='replace')
    except Exception:
        return ""
    finally:
        for p in (img_path, txt_path):
            if p and os.path.exists(p):
                try:
                    os.unlink(p)
                except OSError:
                    pass


# ═══════════════════════════════════════════════════════════════════════════════
#  Public API
# ═══════════════════════════════════════════════════════════════════════════════

def parse_req_excel(file_bytes: bytes, filename: str) -> Dict[str, Any]:
    data = _empty_data()

    # Filename parsing
    _extract_from_filename(data, filename)

    if not file_bytes:
        data["_error"] = "需求评审表文件内容为空"
        return data

    try:
        wb = load_workbook(BytesIO(file_bytes), data_only=True)
    except Exception as e:
        return parse_req_pdf(file_bytes, filename)

    ws = wb.active
    all_cells = []
    all_rows = []
    for row in ws.iter_rows(values_only=True):
        row_text = " ".join([str(c) if c is not None else "" for c in row])
        all_rows.append(row_text)
        for cell in row:
            if cell is not None:
                all_cells.append(str(cell))

    combined = "\n".join(all_cells)

    _extract_from_text(data, combined)

    return data


def parse_req_pdf(file_bytes: bytes, filename: str) -> Dict[str, Any]:
    data = _empty_data()

    # Filename parsing first (most reliable)
    _extract_from_filename(data, filename)

    if not file_bytes:
        data["_error"] = "需求评审表文件内容为空"
        return data

    # OCR-based text extraction
    text = _ocr_pdf_page(file_bytes)
    data["raw_text"] = text

    _extract_from_text(data, text)

    return data
