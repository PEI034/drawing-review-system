"""Parse 样品信息来源统计表 Excel to extract sample source info."""
import re
from typing import Dict, Any, Optional
from io import BytesIO
from openpyxl import load_workbook


def parse_sample(file_bytes: bytes, model: str) -> Dict[str, Any]:
    """
    Parse 样品信息来源统计表 Excel file.
    Looks up row matching the given product model.
    Returns test board size, silk-print info, conformal coating info.
    """
    if not file_bytes:
        return {
            "found": False,
            "测试板尺寸": None,
            "黑色喷码丝印": None,
            "表面三防漆": None,
            "油墨丝印": None,
            "镂空丝印": None,
            "银浆要求": None,
            "锡膏要求": None,
            "all_silk": None,
            "raw_row": None,
            "_error": "样品信息来源统计表文件内容为空",
        }

    try:
        wb = load_workbook(BytesIO(file_bytes), data_only=True)
    except Exception as e:
        return {
            "found": False,
            "测试板尺寸": None,
            "黑色喷码丝印": None,
            "表面三防漆": None,
            "油墨丝印": None,
            "镂空丝印": None,
            "银浆要求": None,
            "锡膏要求": None,
            "all_silk": None,
            "raw_row": None,
            "_error": f"样品信息来源统计表解析失败: {e}",
        }
    ws = wb.active

    # Read header row
    headers = []
    header_row = None
    for i, row in enumerate(ws.iter_rows(values_only=True)):
        row = list(row)
        if any('产品型号' in str(c) or '型号' in str(c) for c in row if c):
            headers = [str(c) if c else '' for c in row]
            header_row = i
            break

    if not header_row:
        # fallback: scan all rows for model pattern
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            row_text = " ".join([str(c) for c in row if c])
            if re.search(r'DDP[A-Z0-9]+', row_text):
                headers = [str(c) if c else '' for c in row]
                header_row = i
                break

    # Build header -> index map
    header_map = {}
    if headers:
        for idx, h in enumerate(headers):
            h_lower = h.lower().strip()
            header_map[h_lower] = idx
            # Aliases
            if '测试板' in h or 'test' in h_lower:
                header_map['test_board_size'] = idx
            if '黑色喷码' in h or '喷码' in h:
                header_map['black_mark'] = idx
            if '三防' in h or '防水漆' in h:
                header_map['conformal'] = idx
            if '油墨丝印' in h or '丝印' in h:
                header_map['ink_silk'] = idx
            if '镂空丝印' in h:
                header_map['hollow_silk'] = idx
            if '双面胶' in h:
                header_map['tape_material'] = idx
            if '银浆' in h or '银面' in h or 'silver' in h_lower:
                header_map['silver_paste'] = idx
            if '锡膏' in h or '焊锡' in h or 'solder' in h_lower:
                header_map['solder_paste'] = idx
            if '产品型号' in h or '型号' in h:
                header_map['model'] = idx
            if '丝印' in h and '油墨' not in h and '镂空' not in h and '黑色' not in h:
                header_map['any_silk'] = idx

    # Find matching row
    model_col = header_map.get('model', 1)
    target_row = None
    for row in ws.iter_rows(min_row=header_row + 2 if header_row is not None else 2, values_only=True):
        if row and row[model_col]:
            cell_text = str(row[model_col]).strip()
            if model.upper() in cell_text.upper():
                target_row = list(row)
                break

    if not target_row:
        # Try exact match
        for row in ws.iter_rows(min_row=header_row + 2 if header_row is not None else 2, values_only=True):
            if row and row[model_col]:
                cell_text = str(row[model_col]).strip()
                if cell_text.upper() == model.upper():
                    target_row = list(row)
                    break

    if not target_row:
        return {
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

    def get_val(key):
        idx = header_map.get(key)
        if idx is not None and idx < len(target_row):
            v = target_row[idx]
            return str(v).strip() if v else None
        return None

    black_mark = get_val('black_mark')
    ink_silk = get_val('ink_silk')
    hollow_silk = get_val('hollow_silk')
    conformal = get_val('conformal')
    silver_paste = get_val('silver_paste')
    solder_paste = get_val('solder_paste')
    test_board = get_val('test_board_size')
    tape_material = get_val('tape_material')

    # Normalize: "有/无" for conformal coating
    has_conformal = None
    if conformal:
        if '有' in conformal:
            has_conformal = '有'
        elif '无' in conformal:
            has_conformal = '无'

    return {
        "found": True,
        "测试板尺寸": test_board,
        "黑色喷码丝印": black_mark,
        "表面三防漆": has_conformal,
        "油墨丝印": ink_silk,
        "镂空丝印": hollow_silk,
        "银浆要求": silver_paste,
        "锡膏要求": solder_paste,
        "双面胶材料": tape_material,
        "all_silk": black_mark or ink_silk or hollow_silk,
        "raw_row": target_row,
    }