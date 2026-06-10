"""Parse requirement review Excel/PDF to extract review sheet info."""
import re
from io import BytesIO
from typing import Dict, Any
from openpyxl import load_workbook


def parse_req_excel(file_bytes: bytes, filename: str) -> Dict[str, Any]:
    data = {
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

    if not file_bytes:
        data["_error"] = "需求评审表文件内容为空"
        return data

    try:
        wb = load_workbook(BytesIO(file_bytes), data_only=True)
    except Exception as e:
        data["_error"] = f"需求评审表解析失败: {e}"
        return data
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

    # 从参数要求一栏提取 DP+三位数字
    # 寻找包含"电性"、"结构"、"线材"、"连接器"、"参数要求"等关键词的行
    param_keywords = ['电性', '结构', '线材', '连接器', '参数要求', '参数']
    for row_text in all_rows:
        has_keyword = any(kw in row_text for kw in param_keywords)
        if has_keyword:
            m = re.search(r'DP\s*(\d{3})\b', row_text, re.IGNORECASE)
            if m:
                data["图号_参数要求"] = m.group().replace(' ', '').upper()
                break
    # 如果参数行未找到，回退到全文搜索
    if not data["图号_参数要求"]:
        m = re.search(r'DP\s*(\d{3})\b', combined, re.IGNORECASE)
        if m:
            data["图号_参数要求"] = m.group().replace(' ', '').upper()

    # 评审表编号: CM268977
    m = re.search(r'CM\s*\d+', combined, re.IGNORECASE)
    if m:
        data["评审表编号"] = m.group().replace(' ', '')

    # 客户编号: DDC273
    m = re.search(r'DDC\s*\d+', combined, re.IGNORECASE)
    if m:
        data["客户编号"] = m.group().replace(' ', '')

    # 客户名称 keywords
    客户_kw = ['上海旦迪', '深圳华信', '北京北斗', '杭州中科', '成都振芯', '深迅通信']
    for kw in 客户_kw:
        if kw in combined:
            data["客户名称"] = kw
            break

    # 产品型号
    m = re.search(r'DDP[A-Z0-9]+', combined)
    if m:
        data["产品型号"] = m.group()

    # 产品编码
    m = re.search(r'C04C\w+', combined)
    if m:
        data["产品编码"] = m.group()

    # 图号
    m = re.search(r'DP\s*(\d+)', combined, re.IGNORECASE)
    if m:
        data["图号"] = m.group().replace(' ', '')

    # 数量
    m = re.search(r'(\d{3,5})\s*个|(\d{3,5})\s*PCS', combined)
    if m:
        data["需求数量"] = int(m.group(1) or m.group(2))

    # 交期
    m = re.search(r'(\d{4}[-年]\d{1,2}[-月]\d{1,2})', combined)
    if m:
        data["交期"] = m.group(1)

    # 新品/首产
    if '首产' in combined or '新品' in combined:
        data["新品首产"] = True

    # 工作温度要求
    m = re.search(r'(-?\d+)\s*°?\s*C\s*[~-]\s*(-?\d+)\s*°?\s*C', combined)
    if m:
        data["工作温度要求"] = f"{m.group(1)}°C~{m.group(2)}°C"

    return data


def parse_req_pdf(file_bytes: bytes, filename: str) -> Dict[str, Any]:
    try:
        import fitz
    except ImportError:
        return {"error": "PyMuPDF not installed"}

    doc = fitz.open(stream=file_bytes, filetype="pdf")
    text = ""
    for page in doc:
        text += page.get_text()
    doc.close()

    # Start with empty data dict instead of calling parse_req_excel on PDF bytes
    data = {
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
        "raw_text": text,
    }

    combined = text

    # 从参数要求区域提取 DP+三位数字
    param_keywords = ['电性', '结构', '线材', '连接器', '参数要求', '参数']
    for line in text.split('\n'):
        has_keyword = any(kw in line for kw in param_keywords)
        if has_keyword:
            m = re.search(r'DP\s*(\d{3})\b', line, re.IGNORECASE)
            if m:
                data["图号_参数要求"] = m.group().replace(' ', '').upper()
                break
    if not data["图号_参数要求"]:
        m = re.search(r'DP\s*(\d{3})\b', combined, re.IGNORECASE)
        if m:
            data["图号_参数要求"] = m.group().replace(' ', '').upper()

    # 评审表编号
    m = re.search(r'CM\s*\d+', combined, re.IGNORECASE)
    if m:
        data["评审表编号"] = m.group().replace(' ', '')
    # 客户编号
    m = re.search(r'DDC\s*\d+', combined, re.IGNORECASE)
    if m:
        data["客户编号"] = m.group().replace(' ', '')
    # 客户名称
    客户_kw = ['上海旦迪', '深圳华信', '北京北斗', '杭州中科', '成都振芯', '深迅通信']
    for kw in 客户_kw:
        if kw in combined:
            data["客户名称"] = kw
            break
    # 产品型号
    m = re.search(r'DDP[A-Z0-9]+', combined)
    if m:
        data["产品型号"] = m.group()
    # 产品编码
    m = re.search(r'C04C\w+', combined)
    if m:
        data["产品编码"] = m.group()
    # 交期
    m = re.search(r'(\d{4}[-年]\d{1,2}[-月]\d{1,2})', combined)
    if m:
        data["交期"] = m.group(1)
    # 数量
    m = re.search(r'(\d{3,5})\s*个|(\d{3,5})\s*PCS', combined)
    if m:
        data["需求数量"] = int(m.group(1) or m.group(2))
    # 工作温度
    m = re.search(r'(-?\d+)\s*°?\s*C\s*[~-]\s*(-?\d+)\s*°?\s*C', combined)
    if m:
        data["工作温度要求"] = f"{m.group(1)}°C~{m.group(2)}°C"

    return data