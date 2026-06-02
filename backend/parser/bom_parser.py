"""Parse BOM Excel file to extract product info and material list."""
import re
from typing import Dict, Any, List, Optional
from openpyxl import load_workbook


def parse_bom(file_bytes: bytes, filename: str) -> Dict[str, Any]:
    data = {
        "产品编码": None,
        "产品型号": None,
        "BOM序列号": None,
        "版本号": None,
        "产品类别": None,
        "物料清单": [],
        "签字信息": {},
        "物料签章": {},
    }

    if not file_bytes:
        data["_error"] = "BOM文件内容为空"
        return data

    try:
        wb = load_workbook(file_bytes, data_only=True)
    except Exception as e:
        data["_error"] = f"BOM文件解析失败: {e}"
        return data
    ws = wb.active

    all_text: List[str] = []
    for row in ws.iter_rows(values_only=True):
        for cell in row:
            if cell is not None:
                all_text.append(str(cell))

    combined = "\n".join(all_text)

    # 产品编码: C04CMA00768
    m = re.search(r'C04C\w+', combined)
    if m:
        data["产品编码"] = m.group()

    # 产品型号: DDP1568S25T4SA396
    m = re.search(r'DDP[A-Z0-9]+', combined)
    if m:
        data["产品型号"] = m.group()

    # BOM序列号/图号: DP396
    m = re.search(r'DP\s*(\d+)', combined, re.IGNORECASE)
    if m:
        data["BOM序列号"] = m.group().replace(' ', '')

    # 版本号
    m = re.search(r'版本[：:\s]*([A-Z]\d)', combined)
    if m:
        data["版本号"] = m.group(1)

    # 产品类别
    if '陶瓷' in combined:
        data["产品类别"] = "陶瓷天线"

    # 物料签字
    签字keywords = ['于云涛', '邬维楠', '李相众', '编制', '审核', '批准']
    for kw in 签字keywords:
        if kw in combined:
            data["签字信息"][kw] = True

    # 物料清单提取 - look for rows with material codes (0504xxx, 0505xxx, etc)
    for row in ws.iter_rows(values_only=True):
        row_text = " ".join([str(c) for c in row if c is not None])
        # Material code pattern
        m = re.findall(r'0[0-9]{5,}', row_text)
        if m:
            item = {
                "物料编码": m[0],
                "原始行": row_text,
            }
            # Extract dimension if present
            dim = re.search(r'(\d+\.?\d*)\s*[×xX*]\s*(\d+\.?\d*)\s*[×xX*]\s*(\d+\.?\d*)', row_text)
            if dim:
                item["尺寸"] = f"{dim.group(1)}×{dim.group(2)}×{dim.group(3)}"
            data["物料清单"].append(item)

    return data