"""Parse BOM Excel file — structured cell-based extraction."""
import re
from io import BytesIO
from typing import Dict, Any, List, Optional
from openpyxl import load_workbook

# Column indices (0-based)
COL_INDEX = {
    "序号": 0,
    "物料编码": 1,
    "物料名称": 2,
    "型号": 3,
    "规格描述": 4,
    "用量": 5,
    "单位": 6,
    "备注": 7,
}


def _cell(row, idx):
    """Safely get cell value as string."""
    if idx < len(row) and row[idx] is not None:
        return str(row[idx]).strip()
    return ""


def parse_bom(file_bytes: bytes, filename: str) -> Dict[str, Any]:
    data = {
        "产品编码": None,
        "产品型号": None,
        "BOM序列号": None,
        "版本号": None,
        "产品类别": None,
        "客户名称": None,
        "拟定日期": None,
        "物料清单": [],
        "签字信息": {},
        "修改记录": [],
    }

    if not file_bytes:
        data["_error"] = "BOM文件内容为空"
        return data

    try:
        wb = load_workbook(BytesIO(file_bytes), data_only=True)
    except Exception as e:
        data["_error"] = f"BOM文件解析失败: {e}"
        return data

    ws = wb.active
    all_rows = list(ws.iter_rows(values_only=True))

    # ── Header info (rows 0-4) ────────────────────────────────────────
    header_map = {
        "产品类别": "产品类别",
        "产品型号": "产品型号",
        "产品编码": "产品编码",
        "BOM序列号": "BOM序列号",
        "客户名称": "客户名称",
        "拟定日期": "拟定日期",
    }

    for row in all_rows[:6]:
        for col_idx, cell in enumerate(row):
            label = str(cell).strip() if cell else ""
            if label in header_map:
                # Find the nearest non-empty cell to the right
                value = ""
                for next_idx in range(col_idx + 1, len(row)):
                    if row[next_idx] is not None and str(row[next_idx]).strip():
                        value = str(row[next_idx]).strip()
                        break
                key = header_map[label]
                data[key] = value

    # 版本号 from footer area
    for row in all_rows:
        for cell in row:
            if cell and "版本号：" in str(cell):
                m = re.search(r"版本号[：:]\s*([A-Z]\d)", str(cell))
                if m:
                    data["版本号"] = m.group(1)

    # ── Find column header row ────────────────────────────────────────
    header_row_idx = None
    col_map = {}
    for i, row in enumerate(all_rows):
        if _cell(row, 0) == "序号" and _cell(row, 1) == "物料编码":
            header_row_idx = i
            # Build column map
            for j, hdr in enumerate(["序号", "物料编码", "物料名称", "型号",
                                      "规格描述", "用量", "单位", "备注"]):
                col_map[hdr] = j
            break

    if header_row_idx is None:
        data["_error"] = "BOM文件未找到物料清单列表头"
        return data

    # ── Material items ────────────────────────────────────────────────
    items = []
    current_seq = None
    current_group = None

    for row in all_rows[header_row_idx + 1:]:
        seq = _cell(row, col_map["序号"])
        code = _cell(row, col_map["物料编码"])
        name = _cell(row, col_map["物料名称"])
        model = _cell(row, col_map["型号"])
        spec = _cell(row, col_map["规格描述"])
        qty = _cell(row, col_map["用量"])
        unit = _cell(row, col_map["单位"])
        remark = _cell(row, col_map["备注"])

        # Stop at revision history or empty section
        if "修改记录" in seq or "修改记录" in code or "修改记录" in name:
            break
        if not code and not name and not seq:
            continue

        # "替代" row → alternative material for same group
        if seq == "替代" and code:
            item = {
                "物料编码": code,
                "物料名称": name,
                "型号": model,
                "规格描述": spec,
                "用量": qty,
                "单位": unit,
                "备注": remark,
                "替代": True,
            }
            if items:
                items[-1].setdefault("替代料", []).append(item)
            continue

        # New item
        item = {
            "物料编码": code,
            "物料名称": name,
            "型号": model,
            "规格描述": spec,
            "用量": qty,
            "单位": unit,
            "备注": remark,
            "替代料": [],
        }
        items.append(item)

    data["物料清单"] = items

    # ── Signatures (footer) ───────────────────────────────────────────
    sign_keywords = ["编制", "审核", "批准"]
    for row in all_rows:
        combined = " ".join([str(c) for c in row if c])
        for kw in sign_keywords:
            if kw in combined:
                # Extract name after keyword
                m = re.search(rf"{kw}[：:]\s*([^\s]+)", combined)
                if m:
                    data["签字信息"][kw] = m.group(1)

    return data
