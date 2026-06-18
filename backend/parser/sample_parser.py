# -*- coding: utf-8 -*-
"""Parse 样品信息来源统计表 Excel to extract sample source info."""
import re
from typing import Dict, Any
from io import BytesIO
from openpyxl import load_workbook


def _build_col_map(headers: list) -> Dict[str, int]:
    """Build column name -> index mapping with aliases."""
    col_map = {}
    for idx, h in enumerate(headers):
        hl = h.strip()
        col_map[hl] = idx
        # Exact column header matching
        if hl == '产品型号':
            col_map['model'] = idx
        elif hl == '测试板尺寸':
            col_map['test_board_size'] = idx
        elif hl == '黑色喷码丝印':
            col_map['black_mark'] = idx
        elif hl == '表面三防漆':
            col_map['conformal'] = idx
        elif hl == '镂空丝印':
            col_map['hollow_silk'] = idx
        elif hl == '油墨丝印':
            col_map['ink_silk'] = idx
        elif hl == '双面胶物料编码':
            col_map['tape_material'] = idx
        elif hl == '陶瓷基体物料编码':
            col_map['ceramic_material'] = idx
        elif hl == '馈针外露尺寸MM /物料编码':
            col_map['pin_expose'] = idx
    return col_map


def _normalize(val) -> str | None:
    """Safely get cell value as stripped string or None."""
    if val is None:
        return None
    s = str(val).strip()
    return s if s else None


def parse_sample(file_bytes: bytes, model: str) -> Dict[str, Any]:
    empty = {
        "found": False,
        "测试板尺寸": None,
        "黑色喷码丝印": None,
        "表面三防漆": None,
        "油墨丝印": None,
        "镂空丝印": None,
        "银浆要求": None,
        "锡膏要求": None,
        "双面胶材料": None,
        "all_silk": None,
        "raw_row": None,
    }

    if not file_bytes:
        empty["_error"] = "样品信息来源统计表文件内容为空"
        return empty

    try:
        wb = load_workbook(BytesIO(file_bytes), data_only=True)
    except Exception as e:
        empty["_error"] = f"样品信息来源统计表解析失败: {e}"
        return empty

    ws = wb.active
    all_rows = list(ws.iter_rows(values_only=True))

    # Find header row (the one containing 产品型号)
    header_row_idx = None
    headers = []
    for i, row in enumerate(all_rows):
        row_list = list(row)
        if any('产品型号' in str(c) or '型号' in str(c) for c in row_list if c):
            headers = [str(c) if c else '' for c in row_list]
            header_row_idx = i
            break

    if header_row_idx is None or not headers:
        empty["_error"] = "未找到表头行"
        return empty

    col_map = _build_col_map(headers)
    model_col = col_map.get('model', 1)

    # Find matching row
    target_row = None
    for row in all_rows[header_row_idx + 1:]:
        if row and model_col < len(row) and row[model_col] is not None:
            cell_text = str(row[model_col]).strip()
            if model.upper() in cell_text.upper() or cell_text.upper() == model.upper():
                target_row = list(row)
                break

    if not target_row:
        empty["_error"] = f"未找到产品型号 {model} 对应的数据行"
        return empty

    # Extract values
    test_board = _normalize(target_row[col_map['test_board_size']]) if 'test_board_size' in col_map else None
    black_mark = _normalize(target_row[col_map['black_mark']]) if 'black_mark' in col_map else None
    conformal = _normalize(target_row[col_map['conformal']]) if 'conformal' in col_map else None
    ink_silk = _normalize(target_row[col_map['ink_silk']]) if 'ink_silk' in col_map else None
    hollow_silk = _normalize(target_row[col_map['hollow_silk']]) if 'hollow_silk' in col_map else None
    tape_material = _normalize(target_row[col_map['tape_material']]) if 'tape_material' in col_map else None

    # Normalize conformal coating: "有/无"
    has_conformal = None
    if conformal:
        if '有' in conformal and '无' not in conformal:
            has_conformal = '有'
        elif '无' in conformal and '有' not in conformal:
            has_conformal = '无'
        else:
            has_conformal = conformal

    return {
        "found": True,
        "测试板尺寸": test_board,
        "黑色喷码丝印": black_mark,
        "表面三防漆": has_conformal,
        "油墨丝印": ink_silk,
        "镂空丝印": hollow_silk,
        "银浆要求": None,   # Not in this table format
        "锡膏要求": None,    # Not in this table format
        "双面胶材料": tape_material,
        "all_silk": black_mark or ink_silk or hollow_silk,
        "raw_row": target_row,
    }
