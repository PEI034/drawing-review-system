"""Parse engineering drawing PDF to extract title block and technical data."""
import re
from typing import Dict, Any, List, Tuple, Optional


# ── OCR fallback (Tesseract) for vector-path text ─────────────────────
_OCR_AVAILABLE = False
try:
    import pytesseract
    from PIL import Image
    import fitz  # for rendering page to image
    pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    _OCR_AVAILABLE = True
except Exception:
    pass


def _ocr_page(page, dpi: int = 200) -> str:
    """Render a PDF page to an image and run Tesseract OCR on it.

    Returns the full OCR text (empty string if OCR unavailable or fails).
    """
    if not _OCR_AVAILABLE:
        return ""
    try:
        mat = fitz.Matrix(dpi / 72, dpi / 72)
        pix = page.get_pixmap(matrix=mat)
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        text = pytesseract.image_to_string(img, lang="chi_sim+eng")
        return text
    except Exception:
        return ""


def _get_words(page) -> List[dict]:
    """Extract individual words with their bounding boxes."""
    words = []
    for w in page.get_text("words"):
        x0, y0, x1, y1, word = w[0], w[1], w[2], w[3], w[4]
        words.append({
            "x0": x0, "y0": y0, "x1": x1, "y1": y1,
            "cx": (x0 + x1) / 2,
            "text": word,
        })
    return words


def _get_blocks(page) -> List[dict]:
    """Extract text blocks with their bounding boxes (preserves multi-line text)."""
    blocks = []
    for b in page.get_text("dict")["blocks"]:
        if b["type"] != 0:
            continue
        texts = []
        for line in b.get("lines", []):
            for span in line.get("spans", []):
                texts.append(span["text"])
        full = "".join(texts).strip()
        if not full:
            continue
        x0, y0, x1, y1 = b["bbox"]
        blocks.append({
            "x0": x0, "y0": y0, "x1": x1, "y1": y1,
            "cx": (x0 + x1) / 2,
            "cy": (y0 + y1) / 2,
            "text": full,
        })
    return blocks


def _find_label(words: List[dict], blocks: List[dict],
                keyword: str) -> Optional[dict]:
    """Find a label by keyword, searching words first then blocks.

    Some PDFs split multi-character labels (e.g. "图" and "号" on
    separate lines), so word-level search may fail.  We fall back
    to block-level text which preserves the full label.
    """
    # Try word-level first
    for w in words:
        if keyword in w["text"]:
            return w
    # Fall back to block-level text
    for b in blocks:
        if keyword in b["text"]:
            return b
    return None


def _value_below(words: List[dict], label: dict,
                 max_dy: float = 150, x_tolerance: float = 10,
                 min_dy: float = 5) -> str:
    """Find the first word below *label* in the same column.

    *min_dy* skips words on the same line as the label (common when a
    block contains both label and value separated by whitespace).
    *max_dy* keeps the search within the same row-group of the table.
    """
    cx = label["cx"]
    matched = [
        w for w in words
        if w["y0"] > label["y1"] + min_dy
        and w["y0"] < label["y1"] + max_dy
        and abs(w["cx"] - cx) < x_tolerance
        and w["text"] not in label.get("text", "")
    ]
    if not matched:
        return ""
    matched.sort(key=lambda w: (w["y0"], w["x0"]))
    return matched[0]["text"]


def _title_block_value(words: List[dict], blocks: List[dict],
                       labels: List[str],
                       x_tolerance: float = 10) -> Tuple[Optional[str], Optional[dict]]:
    """Look up a label keyword and return (value_text, label_anchor)."""
    for label in labels:
        anchor = _find_label(words, blocks, label)
        if anchor:
            val = _value_below(words, anchor, x_tolerance=x_tolerance)
            if val:
                return val, anchor
    return None, None


def _extract_drawing_dims(words: List[dict], page
                          ) -> Tuple[Optional[str], Optional[str], Optional[str], Optional[str]]:
    """Extract ceramic base size, thickness, feed-pin exposure, and tape spec.

    Returns
    -------
    (ceramic_size, thickness, feed_exposure, tape_spec)
    """
    dims = []            # (y_position, value_str, float_val)
    model_hint_size = None
    model_hint_thick = None
    dims_flat = []        # pure numeric values (for tape dimensions)

    for w in words:
        word = w["text"]
        # Model number hint
        if not model_hint_size and word.startswith("DDP"):
            m = re.search(r"S(\d+)T(\d+)", word)
            if m:
                model_hint_size = int(m.group(1))
                model_hint_thick = int(m.group(2))

        # Dimension annotation  X±Y
        m = re.search(r"(\d+\.?\d*)\s*±\s*(\d+\.?\d*)", word)
        if m:
            try:
                dims.append((w["y0"], word, float(m.group(1))))
            except ValueError:
                pass
        # Pure numeric values (potential tape/feed dimensions)
        elif re.match(r"^\d+(\.\d+)?$", word):
            try:
                dims_flat.append((w["y0"], w["x0"], word, float(word)))
            except ValueError:
                pass

    dims.sort(key=lambda d: d[0])
    dims_flat.sort(key=lambda d: d[0])

    if not dims:
        ceramics, thickness = _model_fallback(model_hint_size, model_hint_thick)
        return ceramics, thickness, None, None

    # Find markers
    aa_y = None
    bottom_y = None
    for w in words:
        t = w["text"]
        if t == "A-A":
            aa_y = w["y0"]
        elif t == "BOTTOM":
            bottom_y = w["y0"]

    # ── Ceramic size (长×宽) ─────────────────────────────────────────
    ceramics = None
    candidates = [d for d in dims if aa_y is None or d[0] < aa_y + 50]
    if len(candidates) >= 2:
        from collections import Counter
        val_counts = Counter(d[2] for d in candidates)
        for val, cnt in val_counts.most_common():
            if cnt >= 2:
                size_val = int(val) if val == int(val) else val
                ceramics = f"{size_val}×{size_val}"
                break

    # ── Thickness ─────────────────────────────────────────────────────
    thickness = None
    if aa_y:
        above_aa = [d for d in dims if d[0] < aa_y + 20]
        if above_aa:
            thickness = max(above_aa, key=lambda d: d[0])[1]
    elif len(dims) >= 3:
        if ceramics and len(dims) >= 3:
            thickness = dims[2][1]

    # ── Feed pin exposure (馈针露出) ─────────────────────────────────
    # The ± dimension below A-A (not an aperture ∅) is the exposure length
    feed_exposure = None
    if aa_y:
        near_below = [d for d in dims
                      if d[0] > aa_y - 20
                      and (bottom_y is None or d[0] < bottom_y + 50)
                      and "∅" not in d[1] and "phi" not in d[1].lower()]
        if near_below:
            near_below.sort(key=lambda d: d[0])
            feed_exposure = near_below[0][1]  # first non-∅ dim below A-A

    # ── Tape spec (双面胶规格) ────────────────────────────────────────
    # Find 背胶 text (from blocks for complete text) + two matching
    # numeric values near BOTTOM (in the drawing body, not page edges)
    tape_spec = None
    tape_material = None
    for b in _get_blocks(page):
        if "背胶" in b["text"] or "双面胶" in b["text"]:
            tape_material = b["text"]
            break
    # If "3M" material code missing from block, search the raw text
    if tape_material and "3M" not in tape_material:
        page_text = page.get_text()
        m = re.search(r'3M\d{3,}[A-Z0-9()（）一-鿿，、；：]*', page_text)
        if m:
            tape_material = f"背胶:{m.group()}"
    # Fallback: OCR (vector-path text like 3M9448A not in text layer)
    if tape_material and "3M" not in tape_material:
        ocr_text = _ocr_page(page)
        if ocr_text:
            m = re.search(r'3M\d{3,}[A-Z0-9()（）一-鿿\- ]{1,40}', ocr_text)
            if m:
                code = m.group().strip().replace(' ', '')
                # Merge OCR 3M code into existing material description
                if "背胶" in tape_material:
                    tape_material = f"背胶:{code}"
                else:
                    tape_material = f"{tape_material} {code}"

    if bottom_y:
        pw = page.rect.width
        near_bottom = [
            d for d in dims_flat
            if abs(d[0] - bottom_y) < 120      # d[0]=y0, d[1]=x0, d[2]=word, d[3]=float
            and d[1] > 30 and d[1] < pw - 80
            and d[3] > 5
        ]
        if len(near_bottom) >= 2:
            from collections import Counter
            val_counts = Counter(d[3] for d in near_bottom)
            for val, cnt in val_counts.most_common():
                if cnt >= 2:
                    size_val = int(val) if val == int(val) else val
                    tape_size = f"{size_val}×{size_val}"
                    if tape_material:
                        tape_spec = f"{tape_material} {tape_size}"
                    else:
                        tape_spec = tape_size
                    break

    # Fallback to model
    if not ceramics or not thickness:
        mf_size, mf_thick = _model_fallback(model_hint_size, model_hint_thick)
        if not ceramics:
            ceramics = mf_size
        if not thickness:
            thickness = mf_thick

    return ceramics, thickness, feed_exposure, tape_spec


def _model_fallback(size: Optional[int], thick: Optional[int]
                    ) -> Tuple[Optional[str], Optional[str]]:
    """Fallback: derive size and thickness from model number."""
    ceramics = None
    thickness = None
    if size:
        ceramics = f"{size}×{size}"
    if thick:
        thickness = f"{thick}"
    return ceramics, thickness


def _extract_silk_from_blocks(blocks: list, words: list, text: str) -> dict:
    """Extract structured silk print info from drawing blocks/text.

    Returns dict with keys: 有丝印, 丝印类型, 丝印颜色, 丝印内容
    """
    result = {
        "有丝印": False,
        "丝印类型": None,   # 油墨丝印 / 黑色喷码丝印 / 镂空丝印
        "丝印颜色": None,   # 黑 / 绿
        "丝印内容": None,   # e.g. "字符，效果参考留样件"
    }
    # Check for "无喷码字符或油墨丝印" in text
    if re.search(r'无.*喷码.*丝印', text) or re.search(r'无.*油墨.*丝印', text):
        return result
    for b in blocks:
        t = b["text"]
        if "丝印" not in t:
            continue
        if "无" in t and ("喷码" in t or "油墨" in t):
            continue
        result["有丝印"] = True
        # Extract content after 丝印: (stop at next numbered item)
        m = re.search(r'丝印\s*[:：]?\s*(.+?)(?:\s+\d+[\.、]|$)', t)
        if m:
            content = m.group(1).strip()
            # Remove trailing punctuation
            content = re.sub(r'[。，、；]+$', '', content)
            result["丝印内容"] = content
        # Detect type
        if "油墨丝印" in t or "油墨" in t:
            result["丝印类型"] = "油墨丝印"
            if "黑" in t:
                result["丝印颜色"] = "黑"
            elif "绿" in t:
                result["丝印颜色"] = "绿"
        elif "黑色喷码" in t or "喷码丝印" in t:
            result["丝印类型"] = "黑色喷码丝印"
        elif "镂空丝印" in t or "镂空" in t:
            result["丝印类型"] = "镂空丝印"
        elif "喷码" in t:
            result["丝印类型"] = "喷码"
        # Only first meaningful silk block
        if result["有丝印"]:
            break
    return result


def parse_drawing_pdf(file_bytes: bytes) -> Dict[str, Any]:
    if not file_bytes:
        return {"error": "工程图纸文件内容为空", "产品型号": None}

    try:
        import fitz  # PyMuPDF
    except ImportError:
        return {"error": "PyMuPDF not installed"}

    try:
        doc = fitz.open(stream=file_bytes, filetype="pdf")
    except Exception as e:
        return {"error": f"PDF解析失败: {e}", "产品型号": None}
    if doc.page_count == 0:
        return {"error": "PDF has no pages"}

    page = doc[0]
    text = page.get_text()
    words = _get_words(page)
    blocks = _get_blocks(page)

    data = {
        "raw_text": text,
        "产品型号": None,
        "产品编码": None,
        "图号": None,
        "版本号": None,
        "客户名称": None,
        "设计人": None,
        "审核人": None,
        "陶瓷基体尺寸": None,
        "剖面厚度": None,
        "馈针孔径": None,
        "馈针露出": None,
        "正面银浆": None,
        "背面银浆": None,
        "双面胶规格": None,
        "锡膏要求": None,
        "材料标注": None,
        "工作温度": None,
        "中心频率": None,
        "阻抗标注": None,
        "ROHS": None,
        "测试板尺寸": None,
        "丝印标注": None,
        "三防漆标注": None,
        "丝印类型": None,
        "丝印颜色": None,
        "丝印内容": None,
        "技术要求": [],
    }

    # ═══════════════════════════════════════════════════════════════════════
    #  Position-based title-block extraction (word-level)
    #
    #  Engineering drawings use a tabular title block (图框) where labels
    #  and values live in different cells.  We use word bounding boxes to
    #  find the value that sits below each label in the same column.
    # ═══════════════════════════════════════════════════════════════════════

    # 图号  ─ label "图号" → value e.g. "DP397"
    val, _ = _title_block_value(words, blocks, ["图号"])
    if val:
        data["图号"] = val.replace(" ", "")

    # 版本号  ─ label "版本" → value e.g. "A0"
    val, _ = _title_block_value(words, blocks, ["版本", "版次"])
    if val:
        data["版本号"] = val.replace(" ", "")

    # 设计人  ─ label "设计" → name below
    val, _ = _title_block_value(words, blocks, ["设计", "制图", "DRAWN"])
    if val:
        data["设计人"] = val.replace(" ", "")

    # 审核人  ─ label "审核" → name below
    val, _ = _title_block_value(words, blocks, ["审核", "CHECKED", "APPROVED"])
    if val:
        data["审核人"] = val.replace(" ", "")

    # 产品编码  ─ label "零件号码" → value below (only valid C04C format)
    val, _ = _title_block_value(words, blocks, ["零件号码"])
    if val and re.match(r"C04C\w+", val):
        data["产品编码"] = val.replace(" ", "")

    # ═══════════════════════════════════════════════════════════════════════
    #  Drawing-view dimension extraction
    #
    #  Ceramic base size (长×宽) is annotated as two matching dimensions
    #  in the drawing view (near TOP marking).  Cross-section thickness
    #  appears near the A-A section marking.
    #
    #  Product model encodes these as S{size}T{thickness}.
    # ═══════════════════════════════════════════════════════════════════════
    (data["陶瓷基体尺寸"], data["剖面厚度"],
     data["馈针露出"], data["双面胶规格"]) = _extract_drawing_dims(words, page)

    # ═══════════════════════════════════════════════════════════════════════
    #  Line-by-line regex extraction (for inline / labeled-value text)
    # ═══════════════════════════════════════════════════════════════════════
    #  Technical specifications (工作温度, 中心频率, etc.) usually appear
    #  as labeled values within a single text line, so line-based regex
    #  works well for them.

    lines = text.split("\n")

    for line in lines:
        line = line.strip()
        if not line:
            continue
        upper = line.upper()

        # 产品型号: DDP1568S25T4SA374
        if not data["产品型号"]:
            m = re.search(r"DDP[A-Z0-9]+", line)
            if m:
                data["产品型号"] = m.group()

        # 产品编码 (fallback if positional failed)
        if not data["产品编码"]:
            m = re.search(r"C04C\w+", line)
            if m:
                data["产品编码"] = m.group()

        # 材料标注 — e.g. "1.材料：陶瓷" → "陶瓷"
        if not data["材料标注"]:
            m = re.search(r"(?:\d+[\.、]\s*)?材料[：:]\s*(.+)", line)
            if m:
                data["材料标注"] = m.group(1).strip()

        # 图号 fallback: DP followed by digits, but NOT preceded by D
        # (avoids matching DP1568 inside DDP1568...)
        if not data["图号"]:
            m = re.search(r"(?<!D)DP\s*(\d{3})\b", line, re.IGNORECASE)
            if m:
                data["图号"] = m.group().replace(" ", "")

        # 版本号 fallback: single letter + single digit, standalone
        if not data["版本号"]:
            m = re.search(r"(?<![A-Z])[A-Z]\d(?![A-Z0-9])", line)
            if m:
                data["版本号"] = m.group()

        # 设计人 fallback (if line has 设计：Name)
        if not data["设计人"]:
            m = re.search(r"(?:设计|制图|DRAWN)\s*[：:]\s*(\S+)", line, re.IGNORECASE)
            if m:
                data["设计人"] = m.group(1)

        # 审核人 fallback
        if not data["审核人"]:
            m = re.search(r"(?:审核|CHECKED|APPROVED)\s*[：:]\s*(\S+)", line, re.IGNORECASE)
            if m:
                data["审核人"] = m.group(1)

        # 客户名称
        if not data["客户名称"]:
            客户_kw = ["上海旦迪", "深圳华信", "北京北斗", "杭州中科", "成都振芯", "深迅通信"]
            for kw in 客户_kw:
                if kw in line:
                    data["客户名称"] = kw
                    break

        # 馈针孔径: φ0.8, ∅0.8, phi0.8
        if not data["馈针孔径"]:
            m = re.search(r"[φΦ∅ϕ]\s*(\d+\.?\d*)", line, re.IGNORECASE)
            if not m:
                m = re.search(r"phi\s*(\d+\.?\d*)", line, re.IGNORECASE)
            if m:
                data["馈针孔径"] = f"φ{m.group(1)}"

        # 银浆区域 (for reference; main validation is in BOM/sample)
        if "银面" in upper or "SILVER" in upper or "银浆" in upper:
            if "正面" in upper or "TOP" in upper:
                data["正面银浆"] = line
            elif "背面" in upper or "BOTTOM" in upper or "A-A" in upper:
                data["背面银浆"] = line

        # 工作温度
        if not data["工作温度"]:
            m = re.search(r"(-?\d+)\s*°?\s*C\s*~\s*(-?\d+)\s*°?\s*C", line)
            if m:
                data["工作温度"] = f"{m.group(1)}°C~{m.group(2)}°C"

        # 中心频率
        if not data["中心频率"]:
            m = re.search(r"CF\s*[±±]\s*(\d+)\s*MHz", line, re.IGNORECASE)
            if m:
                data["中心频率"] = f"CF±{m.group(1)}MHz"

        # 阻抗标注 — match line containing BOTH 阻抗 and 测试底板 (e.g. "6.阻抗：70*70测试底板调刻±10Ω")
        if not data["阻抗标注"]:
            if re.search(r"阻抗", line) and re.search(r"测试底板", line):
                data["阻抗标注"] = line
                m = re.search(r"(\d+)\s*[×*×*x]\s*(\d+)", line)
                if m:
                    data["测试板尺寸"] = f"{m.group(1)}×{m.group(2)}"

        # ROHS — strip numbered prefix like "10."
        if "ROHS" in upper:
            data["ROHS"] = re.sub(r"^\d+[\.、]\s*", "", line).strip()

        # 丝印 — also search blocks in TOP/技术要求 area
        if "丝印" in upper and not data["丝印标注"]:
            m = re.search(r"丝印\s*[:：]?\s*(\S+)", line)
            if m:
                data["丝印标注"] = m.group(1)

        # 三防漆 — also search blocks for more thorough detection
        if "三防" in upper or "防水漆" in upper or " conformal" in line.lower():
            data["三防漆标注"] = line

        # 技术要求
        if "技术要求" in line or re.match(r"^\d+\.", line):
            data["技术要求"].append(line)

    # ── 阻抗标注 post-processing — strip numbered prefix ──────────────
    if data["阻抗标注"]:
        data["阻抗标注"] = re.sub(r"^\d+[\.、]\s*阻抗[：:]?\s*", "", data["阻抗标注"]).strip()

    # ── Block-level silk & conformal detection ──────────────────────────
    # Use blocks (which preserve multi-line text) for better detection of
    # silk print type, color, and content
    silk_info = _extract_silk_from_blocks(blocks, words, text)
    if silk_info["有丝印"]:
        if silk_info["丝印类型"] and not data["丝印类型"]:
            data["丝印类型"] = silk_info["丝印类型"]
        if silk_info["丝印颜色"] and not data["丝印颜色"]:
            data["丝印颜色"] = silk_info["丝印颜色"]
        if silk_info["丝印内容"]:
            data["丝印内容"] = silk_info["丝印内容"]
            if not data["丝印标注"]:
                data["丝印标注"] = silk_info["丝印内容"]

    # Also search blocks for 三防漆 if not found by line regex
    if not data["三防漆标注"]:
        for b in blocks:
            if "三防" in b["text"] or "防水漆" in b["text"] or "conformal" in b["text"].lower():
                data["三防漆标注"] = b["text"]
                break

    # ── Post-processing fallback ─────────────────────────────────────────

    # If 图号 still not found, scan words from bottom (title block area)
    if not data["图号"]:
        for w in sorted(words, key=lambda x: -x["y0"]):
            m = re.search(r"(?<!D)DP\s*(\d{3})\b", w["text"])
            if m:
                data["图号"] = m.group().replace(" ", "")
                break

    # If 版本号 still not found, scan title block bottom area
    if not data["版本号"]:
        for w in sorted(words, key=lambda x: -x["y0"]):
            m = re.search(r"(?<![A-Z])[A-Z]\d(?![A-Z0-9])", w["text"])
            if m and w["y0"] > page.rect.height * 0.7:  # bottom 30% of page
                data["版本号"] = m.group()
                break

    doc.close()
    return data


def parse_drawing_dwg(file_bytes: bytes) -> Dict[str, Any]:
    return {
        "error": "DWG格式暂不支持自动解析，请上传PDF格式工程图纸",
        "产品型号": None,
        "产品编码": None,
        "图号": None,
        "版本号": None,
        "客户名称": None,
    }
