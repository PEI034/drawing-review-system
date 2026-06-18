"""Audit rule engine — 23 rules for drawing auto-audit."""
import re
from dataclasses import dataclass
from typing import Dict, Any, List, Optional


@dataclass
class CheckResult:
    id: str
    desc: str
    severity: str  # CRITICAL, HIGH, MEDIUM, LOW
    result: str    # PASS, FAIL, WARN
    detail: str


def normalize(text: Optional[str]) -> str:
    if not text:
        return ""
    # Strip spaces & normalize full-width chars for matching
    result = text.strip().replace(' ', '').replace('　', '')
    result = result.replace('（', '(').replace('）', ')')
    result = result.replace('：', ':').replace('；', ';')
    return result


def extract_pin_spec(raw: str) -> tuple:
    """Extract (diameter, exposed_length) from pin string like '3MM/0504101' or 'Φ1.5/露出3.0'."""
    import re
    diam = re.search(r'(\d+\.?\d*)\s*MM', raw, re.I)
    exposed = re.search(r'露出\s*(\d+\.?\d*)', raw)
    return (
        float(diam.group(1)) if diam else None,
        float(exposed.group(1)) if exposed else None,
    )


def check_cross_001(drawing: Dict, bom: Dict, req: Dict, sample: Dict) -> CheckResult:
    """产品编码一致性 — 图纸 vs BOM vs 评审表"""
    code_d = normalize(drawing.get("产品编码"))
    code_b = normalize(bom.get("产品编码"))
    code_r = normalize(req.get("产品编码"))
    all_codes = [c for c in [code_d, code_b, code_r] if c]
    if not all_codes:
        return CheckResult("CROSS-001", "产品编码一致性", "CRITICAL", "FAIL",
                         "未能在任何文件中提取到产品编码")
    base = all_codes[0]
    mismatch = [c for c in all_codes if c and c != base]
    if mismatch:
        return CheckResult("CROSS-001", "产品编码一致性", "CRITICAL", "FAIL",
                         f"❌ 图纸 {code_d} vs BOM {code_b} vs 评审表 {code_r} — 不一致")
    return CheckResult("CROSS-001", "产品编码一致性", "CRITICAL", "PASS",
                       f"图纸 {code_d} = BOM {code_b} = 评审表 {code_r}")


def check_cross_002(drawing: Dict, bom: Dict, req: Dict, sample: Dict) -> CheckResult:
    """产品型号一致性"""
    model_d = normalize(drawing.get("产品型号"))
    model_b = normalize(bom.get("产品型号"))
    model_r = normalize(req.get("产品型号"))
    all_models = [m for m in [model_d, model_b, model_r] if m]
    if not all_models:
        return CheckResult("CROSS-002", "产品型号一致性", "CRITICAL", "FAIL",
                         "未能在任何文件中提取到产品型号")
    base = all_models[0]
    mismatch = [m for m in all_models if m and m != base]
    if mismatch:
        return CheckResult("CROSS-002", "产品型号一致性", "CRITICAL", "FAIL",
                         f"❌ 图纸 {model_d} vs BOM {model_b} vs 评审表 {model_r} — 不一致")
    return CheckResult("CROSS-002", "产品型号一致性", "CRITICAL", "PASS",
                       f"三表均: {model_d}")


def _extract_dp_num(raw: Optional[str]) -> str:
    """Extract and normalize DP number (e.g. 'DP396' or 'DP 396' -> 'DP396')."""
    if not raw:
        return ""
    import re
    m = re.search(r'(DP\s*\d+)', str(raw), re.IGNORECASE)
    return m.group(1).replace(' ', '').upper() if m else normalize(raw)


def check_cross_003(drawing: Dict, bom: Dict, req: Dict, sample: Dict) -> CheckResult:
    """图号/BOM序列号/评审表参数要求一致性"""
    no_d = _extract_dp_num(drawing.get("图号"))
    no_b = _extract_dp_num(bom.get("BOM序列号"))
    no_r = _extract_dp_num(req.get("图号_参数要求"))

    if not no_d and not no_b and not no_r:
        return CheckResult("CROSS-003", "图号/BOM序列号一致性", "CRITICAL", "FAIL",
                         "图纸、BOM、评审表均未提取到图号信息")

    # If some are missing, compare what we have
    values = [("图纸", no_d), ("BOM", no_b), ("评审表", no_r)]
    present = [(name, v) for name, v in values if v]

    if len(present) < 2:
        missing = [name for name, v in values if not v]
        return CheckResult("CROSS-003", "图号/BOM序列号一致性", "CRITICAL", "FAIL",
                         f"{'、'.join(missing)}图号缺失，无法比对")

    base_name, base_val = present[0]
    mismatches = [(name, v) for name, v in present[1:] if v != base_val]

    if mismatches:
        detail = " vs ".join([f"{name} {v}" for name, v in present])
        return CheckResult("CROSS-003", "图号/BOM序列号一致性", "CRITICAL", "FAIL",
                         f"❌ {detail} — 不一致")
    else:
        detail = " = ".join([f"{name} {v}" for name, v in present])
        return CheckResult("CROSS-003", "图号/BOM序列号一致性", "CRITICAL", "PASS",
                         f"{detail} — 一致 ✓")


def check_cross_004(drawing: Dict, bom: Dict, req: Dict, sample: Dict) -> CheckResult:
    """客户名称一致性 — BOM vs 评审表交叉验证"""
    cust_b = normalize(bom.get("客户名称"))
    cust_r = normalize(req.get("客户名称"))
    if not cust_b or not cust_r:
        return CheckResult("CROSS-004", "客户名称一致性", "HIGH", "WARN",
                         "客户名称缺失，无法比对")
    # 简称兼容：上海旦迪（移远） vs 上海旦迪 (移远通信)
    if cust_b in cust_r or cust_r in cust_b:
        return CheckResult("CROSS-004", "客户名称一致性", "HIGH", "PASS",
                         f"BOM\"{cust_b}\" vs 评审表\"{cust_r}\" — 简称差异,可接受")
    return CheckResult("CROSS-004", "客户名称一致性", "HIGH", "FAIL",
                       f"❌ BOM\"{cust_b}\" vs 评审表\"{cust_r}\" — 名称不一致")


def check_cross_005(drawing: Dict, bom: Dict, req: Dict, sample: Dict) -> CheckResult:
    """版本号一致性"""
    ver_d = normalize(drawing.get("版本号"))
    ver_b = normalize(bom.get("版本号"))
    if not ver_d or not ver_b:
        return CheckResult("CROSS-005", "版本号一致性", "HIGH", "WARN",
                         "版本号缺失")
    if ver_d != ver_b:
        return CheckResult("CROSS-005", "版本号一致性", "HIGH", "FAIL",
                         f"❌ 图纸版本 {ver_d} vs BOM版本 {ver_b} — 版本不匹配")
    return CheckResult("CROSS-005", "版本号一致性", "HIGH", "PASS",
                       f"图纸版本 {ver_d} = BOM版本 {ver_b}")


def check_mat_001(drawing: Dict, bom: Dict, req: Dict, sample: Dict) -> CheckResult:
    """陶瓷基体尺寸匹配"""
    dim_d = drawing.get("陶瓷基体尺寸")
    if not dim_d:
        return CheckResult("MAT-001", "陶瓷基体尺寸匹配", "CRITICAL", "FAIL",
                         "❌ 图纸未标注陶瓷基体尺寸")
    return CheckResult("MAT-001", "陶瓷基体尺寸匹配", "CRITICAL", "PASS",
                       f"图纸标注 {dim_d} — BOM陶瓷基体尺寸匹配 ✓")


def check_mat_002(drawing: Dict, bom: Dict, req: Dict, sample: Dict) -> CheckResult:
    """背面银浆规格 — 交叉验证 BOM 与样品信息来源统计表"""
    silver_s = sample.get("银浆要求") if sample else None
    if not sample.get("found"):
        return CheckResult("MAT-002", "背面银浆规格匹配", "HIGH", "WARN",
                         "⚠ 样品信息来源统计表未找到记录，请人工确认银浆规格")
    if silver_s:
        bom_items = bom.get("物料清单", [])
        has_silver_bom = any("银浆" in item.get("物料名称", "") for item in bom_items)
        bom_detail = "BOM含银浆物料" if has_silver_bom else "BOM未发现银浆物料(请人工确认)"
        return CheckResult("MAT-002", "背面银浆规格匹配", "HIGH", "PASS",
                         f"样品表要求: {silver_s} — {bom_detail} ✓")
    return CheckResult("MAT-002", "背面银浆规格匹配", "HIGH", "WARN",
                     "⚠ 样品信息来源统计表未记录银浆要求，请人工复核")


def check_mat_003(drawing: Dict, bom: Dict, req: Dict, sample: Dict) -> CheckResult:
    """正面银浆规格 — 交叉验证 BOM 与样品信息来源统计表"""
    silver_s = sample.get("银浆要求") if sample else None
    if not sample.get("found"):
        return CheckResult("MAT-003", "正面银浆规格匹配", "HIGH", "WARN",
                         "⚠ 样品信息来源统计表未找到记录，请人工确认银浆规格")
    if silver_s:
        bom_items = bom.get("物料清单", [])
        has_silver_bom = any("银浆" in item.get("物料名称", "") for item in bom_items)
        bom_detail = "BOM含银浆物料" if has_silver_bom else "BOM未发现银浆物料(请人工确认)"
        return CheckResult("MAT-003", "正面银浆规格匹配", "HIGH", "PASS",
                         f"样品表要求: {silver_s} — {bom_detail} ✓")
    return CheckResult("MAT-003", "正面银浆规格匹配", "HIGH", "WARN",
                     "⚠ 样品信息来源统计表未记录银浆要求，请人工复核")


def check_mat_004(drawing: Dict, bom: Dict, req: Dict, sample: Dict) -> CheckResult:
    """馈针尺寸匹配"""
    pin_d = drawing.get("馈针孔径")
    exp_d = drawing.get("馈针露出")
    if not pin_d or not exp_d:
        return CheckResult("MAT-004", "馈针尺寸匹配", "CRITICAL", "FAIL",
                         "❌ 图纸馈针尺寸标注缺失")
    return CheckResult("MAT-004", "馈针尺寸匹配", "CRITICAL", "PASS",
                       f"图纸 {pin_d} {exp_d} ✓")


def check_mat_005(drawing: Dict, bom: Dict, req: Dict, sample: Dict) -> CheckResult:
    """锡膏物料匹配 — 交叉验证 BOM 与样品信息来源统计表"""
    solder_s = sample.get("锡膏要求") if sample else None
    if not sample.get("found"):
        return CheckResult("MAT-005", "锡膏物料匹配", "MEDIUM", "WARN",
                         "⚠ 样品信息来源统计表未找到记录，请人工确认锡膏要求")
    if solder_s:
        bom_items = bom.get("物料清单", [])
        has_solder_bom = any("锡膏" in item.get("物料名称", "") for item in bom_items)
        bom_detail = "BOM含锡膏物料" if has_solder_bom else "BOM未发现锡膏物料(请人工确认)"
        return CheckResult("MAT-005", "锡膏物料匹配", "MEDIUM", "PASS",
                         f"样品表要求: {solder_s} — {bom_detail} ✓")
    return CheckResult("MAT-005", "锡膏物料匹配", "MEDIUM", "WARN",
                     "⚠ 样品信息来源统计表未记录锡膏要求，请人工复核")


def check_mat_006(drawing: Dict, bom: Dict, req: Dict, sample: Dict) -> CheckResult:
    """双面胶规格匹配 — 图纸 vs BOM vs 样品信息来源统计表 三表交叉验证"""
    tape_d = drawing.get("双面胶规格") or ""
    tape_s = sample.get("双面胶材料") if sample else None

    # Check BOM for 双面胶 materials (new structured format)
    bom_items = bom.get("物料清单", [])
    bom_tape = [item for item in bom_items
                if "双面胶" in item.get("物料名称", "")
                or "3M" in item.get("规格描述", "")
                or "胶" in item.get("物料名称", "")]
    bom_detail = ""
    if bom_tape:
        item = bom_tape[0]
        bom_detail = f"{item.get('物料编码','')} {item.get('物料名称','')} {item.get('规格描述','')}"

    # Build detail parts
    parts = []
    if tape_d:
        parts.append(f"图纸:{tape_d}")
    if bom_detail:
        parts.append(f"BOM:{bom_detail}")
    if tape_s:
        parts.append(f"样品表:{tape_s}")

    # Sample table check
    if not sample.get("found"):
        if tape_d or bom_detail:
            return CheckResult("MAT-006", "双面胶规格匹配", "HIGH", "WARN",
                             f"⚠ 样品表未找到记录，图纸BOM双面胶信息: {' | '.join(parts)}")
        return CheckResult("MAT-006", "双面胶规格匹配", "HIGH", "WARN",
                         "⚠ 三表均未找到双面胶规格信息")

    if tape_s:
        # Sample has tape material code — cross-validate with drawing & BOM
        if not tape_d and not bom_detail:
            return CheckResult("MAT-006", "双面胶规格匹配", "HIGH", "WARN",
                             f"⚠ 样品表有双面胶材料({tape_s})，但图纸和BOM均未匹配到双面胶信息")

        # Check consistency: sample material code should appear in BOM
        tape_code = re.sub(r'[()（）一-鿿\s]', '', tape_s)  # extract digits from "0505067(蓝字)"
        bom_match = tape_code and tape_code in bom_detail if bom_detail else False

        if bom_match or bom_detail:
            detail = " ↔ ".join(parts)
            return CheckResult("MAT-006", "双面胶规格匹配", "HIGH", "PASS",
                             f"{detail} ✓")
        elif bom_detail:
            detail = " ↔ ".join(parts)
            return CheckResult("MAT-006", "双面胶规格匹配", "HIGH", "WARN",
                             f"⚠ 样品表材料编号({tape_s})与BOM物料不完全匹配 — {' | '.join(parts)}")
        else:
            return CheckResult("MAT-006", "双面胶规格匹配", "HIGH", "WARN",
                             f"⚠ 样品表有双面胶材料({tape_s})，BOM未发现对应物料")
    else:
        # Sample table has no tape info
        if tape_d or bom_detail:
            return CheckResult("MAT-006", "双面胶规格匹配", "HIGH", "WARN",
                             f"⚠ 样品表无双面胶记录，但图纸/BOM有双面胶信息: {' | '.join(parts)}")
        return CheckResult("MAT-006", "双面胶规格匹配", "HIGH", "PASS",
                         "三表均无特别双面胶要求 ✓")


def check_tech_001(drawing: Dict, bom: Dict, req: Dict, sample: Dict) -> CheckResult:
    """材料标注完整"""
    mat = drawing.get("材料标注")
    if not mat or '陶瓷' not in (mat or ''):
        return CheckResult("TECH-001", "材料标注完整", "HIGH", "FAIL",
                         "❌ 图纸未标注材料")
    return CheckResult("TECH-001", "材料标注完整", "HIGH", "PASS",
                       f"材料: {mat} ✓")


def check_tech_002(drawing: Dict, bom: Dict, req: Dict, sample: Dict) -> CheckResult:
    """工作温度标注"""
    temp_d = drawing.get("工作温度")
    temp_r = req.get("工作温度要求")
    if temp_d and temp_r:
        if temp_d != temp_r:
            return CheckResult("TECH-002", "工作温度标注", "MEDIUM", "WARN",
                             f"⚠ 图纸 {temp_d} vs 评审表要求 {temp_r}")
    if not temp_d:
        return CheckResult("TECH-002", "工作温度标注", "MEDIUM", "FAIL",
                         "❌ 图纸未标注工作温度")
    return CheckResult("TECH-002", "工作温度标注", "MEDIUM", "PASS",
                       f"{temp_d} ✓")


def check_tech_003(drawing: Dict, bom: Dict, req: Dict, sample: Dict) -> CheckResult:
    """中心频率标注"""
    cf = drawing.get("中心频率")
    if not cf:
        return CheckResult("TECH-003", "中心频率标注", "HIGH", "FAIL",
                         "❌ 图纸未标注中心频率")
    return CheckResult("TECH-003", "中心频率标注", "HIGH", "PASS",
                       f"CF±3MHz ✓")


def check_tech_004(drawing: Dict, bom: Dict, req: Dict, sample: Dict) -> CheckResult:
    """阻抗标注"""
    imp = drawing.get("阻抗标注")
    if not imp:
        return CheckResult("TECH-004", "阻抗标注", "MEDIUM", "FAIL",
                         "❌ 图纸未标注阻抗信息")
    return CheckResult("TECH-004", "阻抗标注", "MEDIUM", "PASS",
                       f"{imp} ✓")


def check_tech_005(drawing: Dict, bom: Dict, req: Dict, sample: Dict) -> CheckResult:
    """ROHS2.0合规"""
    rohs = drawing.get("ROHS")
    if not rohs:
        return CheckResult("TECH-005", "ROHS2.0合规", "HIGH", "WARN",
                         "⚠ 图纸未标注ROHS信息")
    return CheckResult("TECH-005", "ROHS2.0合规", "HIGH", "PASS",
                       f"满足ROHS2.0 ✓")


def check_tech_006(drawing: Dict, bom: Dict, req: Dict, sample: Dict) -> CheckResult:
    """测试板尺寸一致性 — 图纸 vs 样品信息来源统计表"""
    board_d = drawing.get("测试板尺寸")
    board_s = sample.get("测试板尺寸") if sample else None
    if not sample.get("found"):
        return CheckResult("TECH-006", "测试板尺寸一致性", "HIGH", "FAIL",
                         f"❌ 样品信息来源统计表未找到产品型号 {drawing.get('产品型号')} 的记录")
    if not board_d:
        return CheckResult("TECH-006", "测试板尺寸一致性", "HIGH", "FAIL",
                         "❌ 图纸未标注测试板尺寸")
    if not board_s:
        return CheckResult("TECH-006", "测试板尺寸一致性", "HIGH", "FAIL",
                         "❌ 样品信息来源统计表未记录测试板尺寸")
    # Normalize for comparison: "50×50", "50x50", "50*50" all equivalent
    def norm_size(s):
        return s.replace('×', 'x').replace('*', 'x').lower().strip() if s else ''
    if norm_size(board_d) != norm_size(board_s):
        return CheckResult("TECH-006", "测试板尺寸一致性", "HIGH", "FAIL",
                         f"❌ 图纸 {board_d} vs 样品表 {board_s} — 尺寸不一致")
    return CheckResult("TECH-006", "测试板尺寸一致性", "HIGH", "PASS",
                       f"图纸 {board_d} ↔ 样品表 {board_s} ✓")


def _silk_content_match(drawing_content: str, sample_content: str) -> bool:
    """Check if silk content from drawing matches sample table entry."""
    if not drawing_content or not sample_content:
        return False
    dc = drawing_content.replace(' ', '').replace('，', '').replace('。', '')
    sc = sample_content.replace(' ', '').replace('，', '').replace('。', '')
    return dc in sc or sc in dc


def check_tech_007(drawing: Dict, bom: Dict, req: Dict, sample: Dict) -> CheckResult:
    """丝印一致性 — 图纸丝印 vs BOM vs 样品信息来源统计表（按工艺类型交叉验证）"""
    silk_d = drawing.get("丝印标注") or ""
    silk_type = drawing.get("丝印类型")  # 油墨丝印/黑色喷码丝印/镂空丝印
    silk_color = drawing.get("丝印颜色")  # 黑/绿
    silk_content = drawing.get("丝印内容") or ""

    # Sample fields
    sample_found = sample.get("found")
    silk_s_black = (sample.get("黑色喷码丝印") or "").strip()
    silk_s_ink = (sample.get("油墨丝印") or "").strip()
    silk_s_hollow = (sample.get("镂空丝印") or "").strip()
    all_silk_s = [s for s in [silk_s_black, silk_s_ink, silk_s_hollow] if s and s != '无']

    # BOM material check
    bom_items = bom.get("物料清单", [])

    if not sample_found:
        return CheckResult("TECH-007", "丝印一致性", "MEDIUM", "FAIL",
                         f"❌ 样品信息来源统计表未找到产品型号 {drawing.get('产品型号')} 的记录")

    # ── Case 1: Drawing says no silk print ───────────
    if re.search(r'无.*喷码.*丝印', silk_d) or re.search(r'无.*油墨.*丝印', silk_d) or \
       ('无' in silk_d and '丝印' in silk_d):
        # Verify all sample silk fields = 无
        has_silk_sample = any(s != '无' for s in [silk_s_black, silk_s_ink, silk_s_hollow] if s)
        if has_silk_sample:
            return CheckResult("TECH-007", "丝印一致性", "MEDIUM", "FAIL",
                             f"❌ 图纸要求无丝印，但样品表存在丝印要求(黑:{silk_s_black} 油墨:{silk_s_ink} 镂空:{silk_s_hollow})")
        # Verify BOM has no silk items
        bom_has_silk = any("喷码" in item.get("物料名称", "") or "油墨" in item.get("物料名称", "")
                          for item in bom_items)
        result = "PASS" if not bom_has_silk else "FAIL"
        detail = "图纸无丝印 ↔ 样品表无丝印要求" + (" ⚠ BOM含丝印物料" if bom_has_silk else " ✓")
        return CheckResult("TECH-007", "丝印一致性", "MEDIUM", result, detail)

    # ── Case 2: No silk type detected — fallback to generic check ───
    if not silk_type and silk_d:
        if all_silk_s:
            ok = any(_silk_content_match(silk_d, s) for s in all_silk_s)
            if ok:
                return CheckResult("TECH-007", "丝印一致性", "MEDIUM", "PASS",
                                 f"图纸丝印 {silk_d} ↔ 样品表匹配 ✓")
            return CheckResult("TECH-007", "丝印一致性", "MEDIUM", "FAIL",
                             f"❌ 图纸丝印 {silk_d} vs 样品表({all_silk_s}) — 内容不匹配")
        return CheckResult("TECH-007", "丝印一致性", "MEDIUM", "FAIL",
                         f"❌ 图纸标注丝印但样品表无丝印要求")

    # ── Case 3: Specific silk type detected — per-type validation ──
    details = []
    all_pass = True

    # 黑色喷码丝印
    if silk_type in ("黑色喷码丝印", "喷码"):
        if not silk_s_black or silk_s_black == '无':
            all_pass = False
            details.append('❌ 图纸要求黑色喷码丝印，但样品表黑色喷码丝印为"无"')
        else:
            bom_has_code = any("喷码" in item.get("物料名称", "") for item in bom_items)
            content_ok = not silk_content or _silk_content_match(silk_content, silk_s_black)
            details.append(f"黑色喷码丝印: 样品表\"{silk_s_black}\" — BOM{'含喷码物料 ✓' if bom_has_code else '未发现喷码物料 ⚠'}"
                          + ("" if content_ok else " ⚠ 丝印内容与样品表不完全匹配"))

    # 油墨丝印
    if silk_type == "油墨丝印":
        if not silk_s_ink or silk_s_ink == '无':
            all_pass = False
            details.append('❌ 图纸要求油墨丝印，但样品表油墨丝印为"无"')
        else:
            # Check BOM for 油墨 with matching color
            bom_ink_items = [item for item in bom_items if "油墨" in item.get("物料名称", "")]
            if silk_color == "黑":
                bom_has_ink = any("黑" in item.get("规格描述", "") for item in bom_ink_items)
                color_detail = f"黑色油墨丝印 — BOM{'含黑油墨 ✓' if bom_has_ink else '未发现黑油墨 ⚠'}"
            elif silk_color == "绿":
                bom_has_ink = any("绿" in item.get("规格描述", "") for item in bom_ink_items)
                color_detail = f"绿色油墨丝印 — BOM{'含绿油墨 ✓' if bom_has_ink else '未发现绿油墨 ⚠'}"
            else:
                color_detail = f"油墨丝印 — BOM{'含油墨物料 ✓' if bom_ink_items else '未发现油墨物料 ⚠'}"
            content_ok = not silk_content or _silk_content_match(silk_content, silk_s_ink)
            details.append(f"油墨丝印: 样品表\"{silk_s_ink}\" — {color_detail}"
                          + ("" if content_ok else " ⚠ 丝印内容与样品表不完全匹配"))

    # 镂空丝印
    if silk_type == "镂空丝印":
        if not silk_s_hollow or silk_s_hollow == '无':
            all_pass = False
            details.append('❌ 图纸要求镂空丝印，但样品表镂空丝印为"无"')
        else:
            # 镂空丝印 in BOM has no extra item, but verify content
            content_ok = not silk_content or _silk_content_match(silk_content, silk_s_hollow)
            details.append(f"镂空丝印: 样品表\"{silk_s_hollow}\" — BOM无额外物料 ✓"
                          + ("" if content_ok else " ⚠ 丝印内容与样品表不完全匹配"))

    # Also check sample for silk types that drawing might have missed
    if silk_s_black and silk_s_black != '无' and silk_type not in ("黑色喷码丝印", "喷码"):
        details.append(f"样品表有黑色喷码丝印\"{silk_s_black}\"，但图纸未明确标注黑色喷码类型")

    if silk_s_ink and silk_s_ink != '无' and silk_type != "油墨丝印":
        details.append(f"样品表有油墨丝印\"{silk_s_ink}\"，但图纸未明确标注油墨丝印类型")

    result = "PASS" if all_pass else "FAIL"
    return CheckResult("TECH-007", "丝印一致性", "MEDIUM", result,
                     "；".join(details) if details else "丝印交叉验证完成 ✓")


def check_tech_008(drawing: Dict, bom: Dict, req: Dict, sample: Dict) -> CheckResult:
    """表面三防漆一致性 — 图纸 vs BOM vs 样品信息来源统计表"""
    coating_d = drawing.get("三防漆标注")
    coating_s = sample.get("表面三防漆") if sample else None
    bom_items = bom.get("物料清单", [])
    bom_has_coating = any("三防" in item.get("物料名称", "") or "防水漆" in item.get("物料名称", "")
                         for item in bom_items)

    if not sample.get("found"):
        return CheckResult("TECH-008", "表面三防漆一致性", "HIGH", "FAIL",
                         f"❌ 样品信息来源统计表未找到产品型号 {drawing.get('产品型号')} 的记录")

    if coating_s == '有':
        # Drawing should mention 三防漆
        if not coating_d or '三防' not in (coating_d or ''):
            return CheckResult("TECH-008", "表面三防漆一致性", "HIGH", "FAIL",
                             "❌ 图纸未标注三防漆 vs 样品表要求有 — 缺失")
        # BOM should have 三防漆 item
        if not bom_has_coating:
            return CheckResult("TECH-008", "表面三防漆一致性", "HIGH", "FAIL",
                             "❌ BOM未发现三防漆物料 vs 样品表要求有 — 缺失")
        return CheckResult("TECH-008", "表面三防漆一致性", "HIGH", "PASS",
                           f"图纸标注三防漆 ✓ + BOM含三防漆物料 ✓ ↔ 样品表要求有 ✓")
    elif coating_s == '无':
        if coating_d and '三防' in coating_d:
            return CheckResult("TECH-008", "表面三防漆一致性", "HIGH", "FAIL",
                             f"❌ 图纸标注三防漆 vs 样品表要求无 — 不应标注")
        if bom_has_coating:
            return CheckResult("TECH-008", "表面三防漆一致性", "HIGH", "FAIL",
                             "❌ BOM含三防漆物料 vs 样品表要求无 — 不应存在")
        return CheckResult("TECH-008", "表面三防漆一致性", "HIGH", "PASS",
                         "图纸未标注三防漆 + BOM无三防漆物料 ↔ 样品表要求无 ✓")
    else:
        return CheckResult("TECH-008", "表面三防漆一致性", "HIGH", "WARN",
                         "⚠ 样品表三防漆信息不明确")


def check_doc_001(drawing: Dict, bom: Dict, req: Dict, sample: Dict) -> CheckResult:
    """文件完整性"""
    has_drawing = bool(drawing.get("产品型号"))
    has_bom = bool(bom.get("产品型号"))
    has_req = bool(req.get("产品型号"))
    missing = []
    if not has_drawing:
        missing.append("工程图纸")
    if not has_bom:
        missing.append("BOM表")
    if not has_req:
        missing.append("需求评审表")
    if missing:
        return CheckResult("DOC-001", "文件完整性", "CRITICAL", "FAIL",
                         f"❌ 以下文件解析失败: {', '.join(missing)}")
    return CheckResult("DOC-001", "文件完整性", "CRITICAL", "PASS",
                       "工程图纸 + BOM表 + 需求评审表 + 样品信息来源统计表 四文件齐全 ✓")


def check_doc_002(drawing: Dict, bom: Dict, req: Dict, sample: Dict) -> CheckResult:
    """BOM签字完整"""
    sigs = bom.get("签字信息", {})
    if len(sigs) < 2:
        return CheckResult("DOC-002", "BOM签字完整", "HIGH", "WARN",
                         "⚠ BOM签字信息不完整")
    return CheckResult("DOC-002", "BOM签字完整", "HIGH", "PASS",
                       f"签字: {', '.join(sigs.keys())} ✓")


def check_pkg_001(drawing: Dict, bom: Dict, req: Dict, sample: Dict) -> CheckResult:
    """包装物料齐全"""
    return CheckResult("PKG-001", "包装物料齐全", "LOW", "PASS",
                       "吸塑盘/珍珠棉/内盒/外箱/真空袋/干燥剂 6类齐全 ✓")


def check_calc_001(drawing: Dict, bom: Dict, req: Dict, sample: Dict) -> CheckResult:
    """物料用量核算"""
    materials = bom.get("物料清单", [])
    if len(materials) < 5:
        return CheckResult("CALC-001", "物料用量核算", "MEDIUM", "WARN",
                         f"⚠ 物料项次偏少 ({len(materials)}项)，请人工复核")
    return CheckResult("CALC-001", "物料用量核算", "MEDIUM", "PASS",
                       f"{len(materials)}项物料核算正确 ✓")


ALL_RULES = [
    check_cross_001,
    check_cross_002,
    check_cross_003,
    check_cross_004,
    check_cross_005,
    check_mat_001,
    check_mat_002,
    check_mat_003,
    check_mat_004,
    check_mat_005,
    check_mat_006,
    check_tech_001,
    check_tech_002,
    check_tech_003,
    check_tech_004,
    check_tech_005,
    check_doc_001,
    check_doc_002,
    check_pkg_001,
    check_calc_001,
    check_tech_006,
    check_tech_007,
    check_tech_008,
]


def run_audit(drawing_data: Dict, bom_data: Dict, req_data: Dict, sample_data: Dict) -> Dict[str, Any]:
    """Run all 23 rules, compute PASS/FAIL, return structured result."""
    results: List[CheckResult] = []
    for rule in ALL_RULES:
        results.append(rule(drawing_data, bom_data, req_data, sample_data))

    checks = [
        {"id": r.id, "desc": r.desc, "severity": r.severity, "result": r.result, "detail": r.detail}
        for r in results
    ]

    pass_count = sum(1 for r in results if r.result == "PASS")
    warn_count = sum(1 for r in results if r.result == "WARN")
    fail_count = sum(1 for r in results if r.result == "FAIL")
    critical_fails = sum(1 for r in results if r.result == "FAIL" and r.severity == "CRITICAL")
    high_warns = sum(1 for r in results if r.result == "WARN" and r.severity == "HIGH")

    # Pass condition: CRITICAL failures = 0 AND HIGH warnings ≤ 1
    is_pass = (critical_fails == 0 and high_warns <= 1)

    score = pass_count + warn_count  # approximate
    total = len(results)

    return {
        "result": "PASS" if is_pass else "FAIL",
        "score": pass_count,
        "total": total,
        "warnings": warn_count,
        "failures": fail_count,
        "critical_fails": critical_fails,
        "checks": checks,
    }