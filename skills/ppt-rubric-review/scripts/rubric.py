#!/usr/bin/env python3
"""Zero-dependency CLI for Handmade PPT Rubric v2.6.

Subcommands:
  guide   Print rubric criteria, anchors, vetoes, signals, and tier thresholds
  scan    Forensic XML/ZIP pre-scan of a .pptx for S1-S13 signals (including
          auto zh/en language detection, bilingual per-slide word budgets,
          multi-slide unpacking rate, non-human URLs/hyperlinks, internal-draft
          citations, defensive notes, stiff AI coinages, color-block overload,
          rainbow/over-colored text restraint, bloated outline slides,
          sub-12.5pt card/body text, cramped wrapping footers, large embedded
          diagram reminders, and small-font/dense/multi-tier-heading readability),
          placeholders, verbatim repetition, leaked AI meta-text, and sampling plan
  init    Create a blank evidence-backed v2.6 review JSON (auto-activates H1-H9)
  score   Validate and score a review JSON (Total, Anti-AI, A-H dims, S-D tier, fix_queue)
  diff    Compare two review rounds (deltas in Total, Anti-AI, vetoes, red flags, items)
"""
from __future__ import annotations

import argparse
from collections import Counter
import colorsys
from decimal import Decimal
from fractions import Fraction
import json
import math
from pathlib import Path
import posixpath
import re
import statistics
import sys
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

RUBRIC_JSON = Path(__file__).resolve().parents[1] / "references" / "rubric-v2.6.json"
NA = "不适用"

NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
}

GENRE_ALIASES = {
    "01": "01",
    "01 人才与项目汇报": "01",
    "人才": "01",
    "项目": "01",
    "汇报": "01",
    "02": "02",
    "02 科技奖答辩": "02",
    "科技奖": "02",
    "答辩": "02",
    "03": "03",
    "03 学术报告": "03",
    "学术": "03",
    "04": "04",
    "04 教学讲授": "04",
    "教学": "04",
    "课程": "04",
    "other": "other",
    "其他": "other",
}

META_LEAK_PATTERNS = [
    r"被裁掉的要点",
    r"口径都记在备注",
    r"以下由\s*AI\s*生成",
    r"待\s*AI\s*补充",
    r"此处插入",
    r"\[待补充\]",
    r"【待填[^】]*】",
    r"[（(]待填[^）)]*[）)]",
    r"[（(]待修改[）)]",
    r"[（(]请填写[^）)]*[）)]",
    r"遗留问题",
    r"\bTODO\b",
    r"\bTBD\b",
    r"\bFIXME\b",
    r"示例编号",
]

BUZZWORD_PATTERNS = [
    "赋能千行百业",
    "数智新生态",
    "全链路闭环",
    "高质量跃升",
    "多维赋能",
    "生态闭环",
    "深度赋能",
    "智慧抓手",
    "提质增效赋能",
    "全方位赋能",
]

# S11: Non-human citation links, raw search syntax, internal-file citations, defensive notes
UNHUMAN_URL_RX = re.compile(
    r"(?:https?://\S*(?:utm_source=|utm_medium=|utm_campaign=|utm_content=|grounding-api-redirect|"
    r"vertexaisearch\.cloud\.google\.com|__biz=|fbclid=|gclid=|spm=|share_token=)\S*"
    r"|https?://(?:www\.)?example\.(?:com|org|net)\S*"
    r"|https?://doi\.org/10\.xxxx/\S*"
    r"|https?://\S{95,}\?\S*&\S*"
    r"|\[[^\]]{1,60}\]\(https?://[^\)]+\)"
    r"|【\d+†[^】]*】"
    r"|\[(?:web|cite|ref):\d+\]"
    r"|\bturn\d+search\d+\b"
    r"|\bcite_(?:start|end)\b)",
    re.IGNORECASE,
)

INTERNAL_CITE_RX = re.compile(
    r"(?:(?:来源|出处|参考|数据来源|图源)[:：\s]{0,4}[^\n]{0,36}"
    r"(?:底表|原表|建议稿|讨论稿|合并版|整理稿|修订稿|初稿|草稿|内部材料|课题组整理|内部统计|"
    r"公开资料整理|调研整理|复算脚本|交付说明|任务书|补充明细|合并对照|汇总表|"
    r"\.md\b|\.docx?\b|\.xlsx?\b|\.csv\b|\.txt\b|workspace/)"
    r"|(?:source|ref|citation)\s*[:：]\s*[^\n]{0,36}"
    r"(?:internal\s+(?:material|doc|note|data)|public\s+sources|draft[_\s-]?v\d|"
    r"\.md\b|\.docx?\b|\.xlsx?\b|\.csv\b|workspace/))",
    re.IGNORECASE,
)

DEFENSIVE_NOTE_RX = re.compile(
    r"(?:留档可查|避免口径争议|含时间戳[^\n]{0,12}可复核|结题前复核|经交叉复算|与验收材料一致|"
    r"本图(?:根据|基于)[^\n]{0,18}(?:整理|绘制)[^\n]{0,10}(?:仅作示意|仅供参考)|仅作示意[^\n]{0,10}不代表|"
    r"数据为(?:模拟|估算|示意)|证据核验截至|口径见项目任务书|"
    r"for\s+illustrative\s+purposes\s+only|illustrative\s+data\s+only|simulated\s+data\s+only|"
    r"verified\s+as\s+of\s+\d{4}-\d{2}|methodology\s+consistent\s+with\s+(?:the\s+)?project\s+charter)",
    re.IGNORECASE,
)

VAGUE_SOURCE_STAMP_RX = re.compile(
    r"^\s*(?:出处|来源|source)\s*[:：]\s*[^\n]{0,40}"
    r"(?:课题组|内部|调研|整理|公开资料|项目计划|任务书|评测|底表|合并版|建议稿|internal|public\s+sources)",
    re.IGNORECASE,
)

# S12: Stiff AI coinages, over-compressed jargon & bureaucratic/internet filler terms
STIFF_COINAGE_PATTERNS = [
    "竞合窗口",
    "先发窗口",
    "领跑势能",
    "先发势能",
    "战略势能",
    "增长势能",
    "固化势能",
    "硬任务已压实",
    "压实硬任务",
    "制度接口",
    "共享基座",
    "数智底座",
    "底层逻辑重塑",
    "范式跃迁",
    "价值跃升",
    "能力跃迁",
    "体系化跃升",
    "战略卡位",
    "生态卡位",
    "战略抓手",
    "核心抓手",
    "重要抓手",
    "队伍底盘",
    "业务底盘",
    "治理场域",
    "前置化解",
    "精准滴灌",
    "靶向发力",
    "同频共振",
    "双向奔赴",
    "深度耦合",
    "多维穿透",
    "全要素联动",
    "跨模融通",
    "算网智融",
    "数智贯通",
    "单点破局",
    "任务颗粒度",
]

# Detect overly long unbroken Chinese modifier chains (3+ stacked '的' or 20+ chars before '的/下/中')
LONG_MODIFIER_RX = re.compile(
    r"(?:[\u4e00-\u9fff]{2,6}的){3,}[\u4e00-\u9fff]{2,6}"
    r"|面向[\u4e00-\u9fff、/·]{14,}的[\u4e00-\u9fff]{2,8}"
)

# S13 readability, bilingual density & heading-stacking patterns
CJK_CHAR_RX = re.compile(r"[\u4e00-\u9fff]")
LATIN_WORD_RX = re.compile(r"[A-Za-z0-9]+(?:[-_/'.][A-Za-z0-9]+)*")
EN_WORD_RX = re.compile(r"[A-Za-z]+(?:[-'][A-Za-z]+)*")
NUM_TOKEN_RX = re.compile(r"\d+(?:[.,%]\d+)*")
COLON_LEAD_RX = re.compile(
    r"^[•·▪▸▶■●○\-–—\s]*(?:[①②③④⑤⑥⑦⑧⑨⑩]|\d+[\.、\)）]|[（(]\d+[）)])?\s*([^\s：:]{2,14})[：:]\s*\S"
)
OUTLINE_TITLE_RX = re.compile(
    r"(?:目录|提纲|大纲|主线|总览|agenda|outline|table\s+of\s+contents|\bcontents\b)",
    re.IGNORECASE,
)


def _is_nonwhite_solid_fill(sp: ET.Element) -> bool:
    sppr = sp.find("p:spPr", NS)
    if sppr is None:
        return False
    sf = sppr.find("a:solidFill", NS)
    if sf is None:
        return False
    srgb = sf.find("a:srgbClr", NS)
    if srgb is not None:
        val = (srgb.attrib.get("val") or "").upper()
        if len(val) == 6:
            try:
                r, g, b = int(val[0:2], 16), int(val[2:4], 16), int(val[4:6], 16)
                if r >= 0xFA and g >= 0xFA and b >= 0xFA:
                    return False
            except ValueError:
                pass
        return True
    sch = sf.find("a:schemeClr", NS)
    if sch is not None:
        val = (sch.attrib.get("val") or "").lower()
        if val in ("bg1", "lt1") and sch.find("a:lumMod", NS) is None and sch.find("a:shade", NS) is None:
            return False
        return True
    return False


_PRST_RGB = {
    "black": (0, 0, 0), "white": (255, 255, 255), "red": (255, 0, 0),
    "dkRed": (139, 0, 0), "green": (0, 128, 0), "dkGreen": (0, 100, 0),
    "blue": (0, 0, 255), "dkBlue": (0, 0, 139), "navy": (0, 0, 128),
    "yellow": (255, 255, 0), "orange": (255, 165, 0), "purple": (128, 0, 128),
    "gray": (128, 128, 128), "grey": (128, 128, 128), "dkGray": (169, 169, 169),
    "ltGray": (211, 211, 211), "silver": (192, 192, 192), "maroon": (128, 0, 0),
    "teal": (0, 128, 128), "cyan": (0, 255, 255), "magenta": (255, 0, 255),
}

_DEFAULT_THEME_SCHEME = {
    "dk1": (0, 0, 0), "lt1": (255, 255, 255), "dk2": (68, 84, 106),
    "lt2": (231, 230, 230), "accent1": (68, 114, 196), "accent2": (237, 125, 49),
    "accent3": (165, 165, 165), "accent4": (255, 192, 0), "accent5": (91, 155, 213),
    "accent6": (112, 173, 71), "hlink": (5, 99, 193), "folHlink": (149, 79, 114),
}

_HUE_ZH = {
    "red": "红", "orange_gold": "橙金", "yellow": "黄",
    "green": "绿", "teal_cyan": "青", "blue": "蓝", "purple": "紫",
}


def _hex_to_rgb(val: str) -> tuple[int, int, int] | None:
    h = (val or "").strip().lstrip("#")
    if len(h) != 6:
        return None
    try:
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    except ValueError:
        return None


def _apply_clr_transforms(rgb: tuple[int, int, int], clr_el: ET.Element) -> tuple[int, int, int]:
    r, g, b = rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0
    tint = clr_el.find("a:tint", NS)
    if tint is not None and "val" in tint.attrib:
        t = int(tint.attrib["val"]) / 100000.0
        r, g, b = r * t + (1.0 - t), g * t + (1.0 - t), b * t + (1.0 - t)
    shade = clr_el.find("a:shade", NS)
    if shade is not None and "val" in shade.attrib:
        s = int(shade.attrib["val"]) / 100000.0
        r, g, b = r * s, g * s, b * s
    lum_mod = clr_el.find("a:lumMod", NS)
    lum_off = clr_el.find("a:lumOff", NS)
    if lum_mod is not None or lum_off is not None:
        h, l, s = colorsys.rgb_to_hls(r, g, b)
        if lum_mod is not None and "val" in lum_mod.attrib:
            l = l * (int(lum_mod.attrib["val"]) / 100000.0)
        if lum_off is not None and "val" in lum_off.attrib:
            l = l + (int(lum_off.attrib["val"]) / 100000.0)
        l = max(0.0, min(1.0, l))
        r, g, b = colorsys.hls_to_rgb(h, l, s)
    return (
        max(0, min(255, int(round(r * 255)))),
        max(0, min(255, int(round(g * 255)))),
        max(0, min(255, int(round(b * 255)))),
    )


def _parse_theme_colors(zf: ZipFile, names: set[str]) -> tuple[dict[str, tuple[int, int, int]], dict[str, str]]:
    scheme = dict(_DEFAULT_THEME_SCHEME)
    theme_files = sorted(n for n in names if re.match(r"ppt/theme/theme\d+\.xml$", n))
    if theme_files:
        try:
            troot = ET.fromstring(zf.read(theme_files[0]))
            clr_scheme = troot.find(".//a:clrScheme", NS)
            if clr_scheme is not None:
                for child in clr_scheme:
                    tag = child.tag.split("}")[-1]
                    srgb = child.find("a:srgbClr", NS)
                    sysc = child.find("a:sysClr", NS)
                    if srgb is not None and "val" in srgb.attrib:
                        rgb = _hex_to_rgb(srgb.attrib["val"])
                        if rgb:
                            scheme[tag] = rgb
                    elif sysc is not None and "lastClr" in sysc.attrib:
                        rgb = _hex_to_rgb(sysc.attrib["lastClr"])
                        if rgb:
                            scheme[tag] = rgb
        except ET.ParseError:
            pass
    cmap = {
        "bg1": "lt1", "tx1": "dk1", "bg2": "lt2", "tx2": "dk2",
        "accent1": "accent1", "accent2": "accent2", "accent3": "accent3",
        "accent4": "accent4", "accent5": "accent5", "accent6": "accent6",
        "hlink": "hlink", "folHlink": "folHlink",
    }
    masters = sorted(n for n in names if re.match(r"ppt/slideMasters/slideMaster\d+\.xml$", n))
    if masters:
        try:
            mroot = ET.fromstring(zf.read(masters[0]))
            el = mroot.find("p:clrMap", NS)
            if el is not None:
                for k, v in el.attrib.items():
                    cmap[k] = v
        except ET.ParseError:
            pass
    return scheme, cmap


def _resolve_solid_fill_rgb(
    fill_el: ET.Element | None,
    scheme: dict[str, tuple[int, int, int]],
    cmap: dict[str, str],
) -> tuple[int, int, int] | None:
    if fill_el is None:
        return None
    srgb = fill_el.find("a:srgbClr", NS)
    if srgb is not None and "val" in srgb.attrib:
        rgb = _hex_to_rgb(srgb.attrib["val"])
        return _apply_clr_transforms(rgb, srgb) if rgb else None
    sch = fill_el.find("a:schemeClr", NS)
    if sch is not None and "val" in sch.attrib:
        key = sch.attrib["val"]
        rgb = scheme.get(cmap.get(key, key))
        return _apply_clr_transforms(rgb, sch) if rgb else None
    prst = fill_el.find("a:prstClr", NS)
    if prst is not None and "val" in prst.attrib:
        rgb = _PRST_RGB.get(prst.attrib["val"])
        return _apply_clr_transforms(rgb, prst) if rgb else None
    sysc = fill_el.find("a:sysClr", NS)
    if sysc is not None and "lastClr" in sysc.attrib:
        rgb = _hex_to_rgb(sysc.attrib["lastClr"])
        return _apply_clr_transforms(rgb, sysc) if rgb else None
    return None


def _classify_text_rgb(rgb: tuple[int, int, int]) -> tuple[bool, str]:
    """Return (is_chromatic, hue_family). Neutral ink (black/gray/white/dark charcoal) returns (False, 'neutral')."""
    r, g, b = rgb
    mx, mn = max(r, g, b), min(r, g, b)
    chroma = mx - mn
    h, s, _ = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
    lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255.0
    if chroma <= 22 or (s <= 0.14 and chroma <= 32):
        return (False, "neutral")
    if lum <= 0.28 and chroma <= 42 and s <= 0.42:
        return (False, "neutral")
    deg = h * 360.0
    if deg < 16 or deg >= 338:
        fam = "red"
    elif deg < 46:
        fam = "orange_gold"
    elif deg < 72:
        fam = "yellow"
    elif deg < 158:
        fam = "green"
    elif deg < 196:
        fam = "teal_cyan"
    elif deg < 258:
        fam = "blue"
    else:
        fam = "purple"
    return (True, fam)


def _analyze_slide_font_colors(
    root: ET.Element,
    sh: int,
    scheme: dict[str, tuple[int, int, int]],
    cmap: dict[str, str],
) -> dict:
    """Measure non-title, non-footer, non-grouped body & prose text color restraint (S9/E1/E3)."""
    body_chars = 0
    body_chrom = 0
    body_hues: Counter[str] = Counter()
    prose_chars = 0
    prose_chrom = 0
    prose_hues: Counter[str] = Counter()

    def proc_txb(txb: ET.Element) -> None:
        nonlocal body_chars, body_chrom, prose_chars, prose_chrom
        for p in txb.findall("a:p", NS):
            p_txt = "".join((r.find("a:t", NS).text or "") for r in p.findall("a:r", NS))
            p_len = len(re.sub(r"\s+", "", p_txt))
            is_prose = p_len >= 10
            ppr = p.find("a:pPr", NS)
            p_def_rgb = (
                _resolve_solid_fill_rgb(ppr.find("a:defRPr/a:solidFill", NS), scheme, cmap)
                if ppr is not None
                else None
            )
            for r in p.findall("a:r", NS):
                t_el = r.find("a:t", NS)
                if t_el is None or not t_el.text:
                    continue
                n = len(re.sub(r"\s+", "", t_el.text))
                if n == 0:
                    continue
                rpr = r.find("a:rPr", NS)
                if rpr is not None and rpr.find("a:hlinkClick", NS) is not None:
                    continue
                rgb = (
                    _resolve_solid_fill_rgb(rpr.find("a:solidFill", NS), scheme, cmap)
                    if rpr is not None
                    else None
                )
                if rgb is None:
                    rgb = p_def_rgb if p_def_rgb is not None else (0, 0, 0)
                is_ch, fam = _classify_text_rgb(rgb)
                body_chars += n
                if is_ch:
                    body_chrom += n
                    body_hues[fam] += n
                if is_prose:
                    prose_chars += n
                    if is_ch:
                        prose_chrom += n
                        prose_hues[fam] += n

    sp_tree = root.find("p:cSld/p:spTree", NS)
    if sp_tree is not None:
        for sp in sp_tree.findall("p:sp", NS):
            ph = sp.find(".//p:ph", NS)
            ptype = ph.attrib.get("type", "") if ph is not None else ""
            if ptype in ("sldNum", "ftr", "dt", "title", "ctrTitle"):
                continue
            xf = sp.find("p:spPr/a:xfrm", NS)
            if xf is not None:
                off = xf.find("a:off", NS)
                ext = xf.find("a:ext", NS)
                y_f = int(off.attrib.get("y", "0")) / sh if off is not None else 0.5
                h_f = int(ext.attrib.get("cy", "0")) / sh if ext is not None else 0.2
                if (y_f < 0.14 and h_f < 0.18) or y_f >= 0.89:
                    continue
            txb = sp.find("p:txBody", NS)
            if txb is not None:
                proc_txb(txb)
        for gf in sp_tree.findall("p:graphicFrame", NS):
            tbl = gf.find(".//a:tbl", NS)
            if tbl is not None:
                for tc in tbl.findall(".//a:tc", NS):
                    txb = tc.find("a:txBody", NS)
                    if txb is not None:
                        proc_txb(txb)

    return {
        "body_chars": body_chars,
        "body_chrom": body_chrom,
        "body_hues": body_hues,
        "prose_chars": prose_chars,
        "prose_chrom": prose_chrom,
        "prose_hues": prose_hues,
    }


def load_rubric(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("version") not in ("v2.2", "v2.3", "v2.4", "v2.5", "v2.6"):
        raise ValueError("仅支持 v2.6（及兼容 v2.2–v2.5）JSON 量表（references/rubric-v2.6.json）。")
    return data


def normalize_genre(raw: str) -> str:
    key = raw.strip()
    if key in GENRE_ALIASES:
        return GENRE_ALIASES[key]
    raise ValueError(f"未知体裁 {raw!r}，可选：01 / 02 / 03 / 04 / other")


def rounded(value: Fraction, places: int = 2) -> Decimal:
    scale = 10 ** places
    units = int(value * scale + Fraction(1, 2))
    return Decimal(units) / scale


def active_criteria_ids(rubric: dict, genre_key: str) -> tuple[list[str], list[str]]:
    active_h = set(rubric["genres"][genre_key]["active_h"])
    page_ids = []
    overall_ids = []
    for code, item in rubric["criteria"].items():
        if item["dim"] == "H" and code not in active_h:
            continue
        if item["scope"] == "逐页":
            page_ids.append(code)
        else:
            overall_ids.append(code)
    return page_ids, overall_ids


# =============================================================================
# SUBCOMMAND: guide
# =============================================================================
def cmd_guide(rubric: dict, genre: str | None, fmt: str) -> str:
    if fmt == "json":
        if genre:
            gk = normalize_genre(genre)
            p_ids, o_ids = active_criteria_ids(rubric, gk)
            keep = set(p_ids) | set(o_ids)
            filtered = dict(rubric)
            filtered["selected_genre"] = rubric["genres"][gk]
            filtered["criteria"] = {k: v for k, v in rubric["criteria"].items() if k in keep}
            return json.dumps(filtered, ensure_ascii=False, indent=2)
        return json.dumps(rubric, ensure_ascii=False, indent=2)

    guides = rubric.get("core_guidelines") or rubric.get("personal_guidelines") or []
    lines = [
        f"# {rubric['title']}",
        "",
        f"- 默认修订目标分：**{rubric['default_target']}**（S 级门槛：整体 ≥88 且去 AI 味 ≥85，0 否决，0 红灯，0 整稿零分，含 0 分页 ≤10%）",
        f"- 核心制作底线（P1–P{len(guides)}）：" + "；".join(f"{p['id']} {p['rule']}" for p in guides),
        "",
        "## 一、交付否决项（V1–V4，命中任一即 D 级阻断）",
    ]
    for vid, v in rubric["vetoes"].items():
        lines.append(f"- **{vid} {v['title']}**：{v['condition']}")

    lines.append("")
    lines.append(f"## 二、AI 味与工序风险指纹（S1–S{len(rubric['signals'])}，0 无 / 1 轻度 / 2 显著红灯）")
    for sid, s in rubric["signals"].items():
        tag = "工序" if s["category"] == "process" else "AI味"
        lines.append(f"- **{sid} [{tag}] {s['title']}**：{s['criteria']}")

    lines.append("")
    if genre:
        gk = normalize_genre(genre)
        p_ids, o_ids = active_criteria_ids(rubric, gk)
        keep = set(p_ids) | set(o_ids)
        lines.append(f"## 三、当前体裁启用条目（{rubric['genres'][gk]['label']}，共 {len(keep)} 项 / 满权 {sum(rubric['criteria'][k]['weight'] for k in keep)}）")
    else:
        keep = set(rubric["criteria"].keys())
        lines.append("## 三、全部评分条目（23 通用 88 权 + 9 预置体裁项启用 3 项 12 权 = 26 实评项 / 满权 100）")

    for code, item in rubric["criteria"].items():
        if code not in keep:
            continue
        star = "★" if item["anti_ai"] else ""
        na_tag = "，可不适用" if item["allows_na"] else ""
        lines.append(f"### {code}{star} {item['title']}（{item['scope']}，{item['weight']} 权{na_tag}）")
        lines.append(f"- 核查：{item['how']}")
        lines.append(f"- 0 分：{item['anchors']['0']}")
        lines.append(f"- 1 分：{item['anchors']['1']}")
        lines.append(f"- 2 分：{item['anchors']['2']}")
    return "\n".join(lines)


# =============================================================================
# SUBCOMMAND: scan (Pure-stdlib PPTX forensic scanner)
# =============================================================================
def _norm_target(base_part: str, target: str) -> str:
    if target.startswith("/"):
        return target.lstrip("/")
    base_dir = posixpath.dirname(base_part)
    return posixpath.normpath(posixpath.join(base_dir, target))


def _read_rels(zf: ZipFile, part_path: str) -> dict[str, tuple[str, str]]:
    rels_path = posixpath.join(posixpath.dirname(part_path), "_rels", posixpath.basename(part_path) + ".rels")
    if rels_path not in zf.namelist():
        return {}
    root = ET.fromstring(zf.read(rels_path))
    out = {}
    for rel in root.findall("rel:Relationship", NS):
        rid = rel.attrib.get("Id", "")
        rtype = rel.attrib.get("Type", "")
        tgt = rel.attrib.get("Target", "")
        if rel.attrib.get("TargetMode") == "External":
            out[rid] = (rtype, tgt)
        else:
            out[rid] = (rtype, _norm_target(part_path, tgt))
    return out


def _slide_paths_in_order(zf: ZipFile) -> tuple[list[str], int, int]:
    pres = ET.fromstring(zf.read("ppt/presentation.xml"))
    rels = _read_rels(zf, "ppt/presentation.xml")
    sld_sz = pres.find("p:sldSz", NS)
    sw = int(sld_sz.attrib.get("cx", "12192000")) if sld_sz is not None else 12192000
    sh = int(sld_sz.attrib.get("cy", "6858000")) if sld_sz is not None else 6858000

    paths = []
    for sld_id in pres.findall("p:sldIdLst/p:sldId", NS):
        rid = sld_id.attrib.get(f"{{{NS['r']}}}id", "")
        if rid in rels:
            paths.append(rels[rid][1])
    return paths, sw, sh


def _extract_text_runs(root: ET.Element) -> tuple[list[str], list[int]]:
    paras = []
    sizes = []
    for p in root.findall(".//a:p", NS):
        buf = []
        for r in p.findall(".//a:r", NS):
            rpr = r.find("a:rPr", NS)
            if rpr is not None and "sz" in rpr.attrib:
                try:
                    sizes.append(int(rpr.attrib["sz"]))
                except ValueError:
                    pass
            t = r.find("a:t", NS)
            if t is not None and t.text:
                buf.append(t.text)
        for fld in p.findall(".//a:fld", NS):
            t = fld.find("a:t", NS)
            if t is not None and t.text:
                buf.append(t.text)
        line = "".join(buf).strip()
        if line:
            paras.append(line)
    return paras, sizes


def _visual_char_len(text: str) -> float:
    return len(CJK_CHAR_RX.findall(text)) + 1.8 * len(LATIN_WORD_RX.findall(text))


def _percentile(vals: list[float], q: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = (len(s) - 1) * q
    lo = int(math.floor(idx))
    hi = int(math.ceil(idx))
    if lo == hi:
        return s[lo]
    return s[lo] + (s[hi] - s[lo]) * (idx - lo)


def _weighted_percentile(pairs: list[tuple[float, float]], q: float) -> float:
    if not pairs:
        return 0.0
    s = sorted(pairs, key=lambda x: x[0])
    total_w = sum(w for _, w in s)
    if total_w <= 0:
        return 0.0
    target = total_w * q
    acc = 0.0
    for val, w in s:
        acc += w
        if acc >= target:
            return val
    return s[-1][0]


def _parse_master_tx_sizes(zf: ZipFile, names: set[str]) -> dict[str, dict[int, float]]:
    out: dict[str, dict[int, float]] = {"title": {}, "body": {}, "other": {}}
    masters = sorted(n for n in names if re.match(r"ppt/slideMasters/slideMaster\d+\.xml$", n))
    if not masters:
        return out
    try:
        root = ET.fromstring(zf.read(masters[0]))
    except ET.ParseError:
        return out
    tx = root.find("p:txStyles", NS)
    if tx is None:
        return out
    for key, tag in (("title", "p:titleStyle"), ("body", "p:bodyStyle"), ("other", "p:otherStyle")):
        el = tx.find(tag, NS)
        if el is None:
            continue
        for lvl in range(1, 10):
            lp = el.find(f"a:lvl{lvl}pPr", NS)
            if lp is not None:
                dr = lp.find("a:defRPr", NS)
                if dr is not None and dr.attrib.get("sz"):
                    try:
                        out[key][lvl - 1] = int(dr.attrib["sz"]) / 100.0
                    except ValueError:
                        pass
    return out


def _parse_layout_ph_sizes(zf: ZipFile, names: set[str], layout_path: str) -> dict[tuple[str, str], dict[int, float]]:
    out: dict[tuple[str, str], dict[int, float]] = {}
    if not layout_path or layout_path not in names:
        return out
    try:
        root = ET.fromstring(zf.read(layout_path))
    except ET.ParseError:
        return out
    for sp in root.findall(".//p:sp", NS):
        ph = sp.find(".//p:ph", NS)
        if ph is None:
            continue
        ptype = ph.attrib.get("type", "")
        pidx = ph.attrib.get("idx", "")
        lvls: dict[int, float] = {}
        lst = sp.find(".//a:lstStyle", NS)
        if lst is not None:
            for lvl in range(1, 10):
                lp = lst.find(f"a:lvl{lvl}pPr", NS)
                if lp is not None:
                    dr = lp.find("a:defRPr", NS)
                    if dr is not None and dr.attrib.get("sz"):
                        try:
                            lvls[lvl - 1] = int(dr.attrib["sz"]) / 100.0
                        except ValueError:
                            pass
        for p in sp.findall(".//a:p", NS):
            ppr = p.find("a:pPr", NS)
            lv = int(ppr.attrib.get("lvl", "0")) if (ppr is not None and ppr.attrib.get("lvl")) else 0
            if lv not in lvls:
                if ppr is not None:
                    dr = ppr.find("a:defRPr", NS)
                    if dr is not None and dr.attrib.get("sz"):
                        try:
                            lvls[lv] = int(dr.attrib["sz"]) / 100.0
                        except ValueError:
                            pass
                for r in p.findall("a:r", NS):
                    rpr = r.find("a:rPr", NS)
                    if rpr is not None and rpr.attrib.get("sz"):
                        try:
                            lvls[lv] = int(rpr.attrib["sz"]) / 100.0
                            break
                        except ValueError:
                            pass
        if lvls:
            out[(ptype, pidx)] = lvls
            if ptype and (ptype, "") not in out:
                out[(ptype, "")] = lvls
    return out


def _analyze_slide_readability(
    root: ET.Element,
    sw: int,
    sh: int,
    scale_to_75: float,
    master_sizes: dict[str, dict[int, float]],
    layout_sizes: dict[tuple[str, str], dict[int, float]],
) -> dict:
    """Measure height-normalized body/prose font sizes, density, and multi-tier heading stacking."""
    shapes: list[dict] = []

    def walk(parent: ET.Element, in_group: bool = False) -> None:
        for sp in parent.findall("p:sp", NS):
            ph = sp.find(".//p:ph", NS)
            ptype = ph.attrib.get("type", "") if ph is not None else ""
            pidx = ph.attrib.get("idx", "") if ph is not None else ""
            if ptype in ("sldNum", "ftr", "dt"):
                continue
            xfrm = sp.find("p:spPr/a:xfrm", NS)
            x = y = w = h = None
            if xfrm is not None:
                off = xfrm.find("a:off", NS)
                ext = xfrm.find("a:ext", NS)
                if off is not None and ext is not None:
                    x = int(off.attrib.get("x", "0")) / sw
                    y = int(off.attrib.get("y", "0")) / sh
                    w = int(ext.attrib.get("cx", "0")) / sw
                    h = int(ext.attrib.get("cy", "0")) / sh
            tx = sp.find("p:txBody", NS)
            if tx is None:
                continue
            lst_sz: dict[int, float] = {}
            lst = tx.find("a:lstStyle", NS)
            if lst is not None:
                for lv in range(1, 10):
                    lp = lst.find(f"a:lvl{lv}pPr", NS)
                    if lp is not None:
                        dr = lp.find("a:defRPr", NS)
                        if dr is not None and dr.attrib.get("sz"):
                            try:
                                lst_sz[lv - 1] = int(dr.attrib["sz"]) / 100.0
                            except ValueError:
                                pass
            is_tph = ptype in ("title", "ctrTitle")
            mcat = "title" if is_tph else ("body" if ptype in ("body", "subTitle", "obj") else "other")
            lay_lvls = layout_sizes.get((ptype, pidx)) or layout_sizes.get((ptype, "")) or {}
            paras = []
            for p in tx.findall("a:p", NS):
                ppr = p.find("a:pPr", NS)
                lv = int(ppr.attrib.get("lvl", "0")) if (ppr is not None and ppr.attrib.get("lvl")) else 0
                p_def = None
                if ppr is not None:
                    dr = ppr.find("a:defRPr", NS)
                    if dr is not None and dr.attrib.get("sz"):
                        try:
                            p_def = int(dr.attrib["sz"]) / 100.0
                        except ValueError:
                            pass
                runs = []
                for r in p.findall("a:r", NS):
                    t_el = r.find("a:t", NS)
                    t = t_el.text if (t_el is not None and t_el.text) else ""
                    if not t.strip():
                        continue
                    rpr = r.find("a:rPr", NS)
                    sz = None
                    if rpr is not None and rpr.attrib.get("sz"):
                        try:
                            sz = int(rpr.attrib["sz"]) / 100.0
                        except ValueError:
                            pass
                    bld = (rpr is not None and rpr.attrib.get("b") == "1")
                    if sz is None:
                        sz = (
                            p_def or lst_sz.get(lv) or lay_lvls.get(lv) or lay_lvls.get(0)
                            or master_sizes[mcat].get(lv) or master_sizes[mcat].get(0)
                            or (32.0 if is_tph else 18.0)
                        )
                    runs.append((t, sz * scale_to_75, bld))
                ft = "".join(t for t, _, _ in runs).strip()
                if ft:
                    if re.fullmatch(r"\d{1,3}(?:\s*/\s*\d{1,3})?", ft) and y is not None and (y > 0.88 or y < 0.12):
                        continue
                    paras.append((ft, runs, lv))
            if paras:
                shapes.append({"tph": is_tph, "x": x, "y": y, "w": w, "h": h, "paras": paras, "tbl": False, "in_group": in_group})

        for gf in parent.findall("p:graphicFrame", NS):
            tbl = gf.find(".//a:tbl", NS)
            if tbl is None:
                continue
            paras = []
            for tc in tbl.findall(".//a:tc", NS):
                for p in tc.findall(".//a:p", NS):
                    runs = []
                    for r in p.findall("a:r", NS):
                        t_el = r.find("a:t", NS)
                        t = t_el.text if (t_el is not None and t_el.text) else ""
                        if not t.strip():
                            continue
                        rpr = r.find("a:rPr", NS)
                        sz_raw = 14.0
                        if rpr is not None and rpr.attrib.get("sz"):
                            try:
                                sz_raw = int(rpr.attrib["sz"]) / 100.0
                            except ValueError:
                                pass
                        bld = (rpr is not None and rpr.attrib.get("b") == "1")
                        runs.append((t, sz_raw * scale_to_75, bld))
                    ft = "".join(t for t, _, _ in runs).strip()
                    if ft:
                        paras.append((ft, runs, 0))
            if paras:
                shapes.append({"tph": False, "x": 0.05, "y": 0.25, "w": 0.9, "h": 0.5, "paras": paras, "tbl": True, "in_group": in_group})

        for grp in parent.findall("p:grpSp", NS):
            walk(grp, in_group=True)

    sp_tree = root.find("p:cSld/p:spTree", NS)
    if sp_tree is not None:
        walk(sp_tree)

    tot_vis = sum(_visual_char_len(pt) for sh_obj in shapes for pt, _, _ in sh_obj["paras"])
    non_footer_texts = []
    for sh_obj in shapes:
        if sh_obj["y"] is not None and sh_obj["y"] >= 0.90 and not sh_obj["tbl"]:
            continue
        for pt, _, _ in sh_obj["paras"]:
            non_footer_texts.append(pt)
    nf_joined = "\n".join(non_footer_texts)
    cjk_cnt_nf = len(CJK_CHAR_RX.findall(nf_joined))
    en_word_cnt = len(EN_WORD_RX.findall(nf_joined))
    num_tok_cnt = len(NUM_TOKEN_RX.findall(nf_joined))
    zh_units = cjk_cnt_nf + en_word_cnt + num_tok_cnt

    t_idx = -1
    t_sz = 0.0
    title_raw = ""
    for si, sh_obj in enumerate(shapes):
        if sh_obj["tbl"]:
            continue
        mx = max(sz for _, runs, _ in sh_obj["paras"] for _, sz, _ in runs)
        if sh_obj["tph"]:
            t_idx = si
            t_sz = mx
            title_raw = " ".join(pt for pt, _, _ in sh_obj["paras"])[:60]
            break
        if sh_obj["y"] is not None and sh_obj["y"] < 0.22 and mx > t_sz:
            t_idx = si
            t_sz = mx
            title_raw = " ".join(pt for pt, _, _ in sh_obj["paras"])[:60]
    title_norm = re.sub(r"[\s:：\-–—\(\)（）\[\]0-9\.]+$", "", title_raw.strip().lower())

    body_pairs: list[tuple[float, float]] = []
    prose_pairs: list[tuple[float, float]] = []
    body_boxes = 0
    top_sub_layers = 0
    sec_hdr_boxes = 0
    sec_hdr_sizes: set[int] = set()
    colon_leads = 0
    small_card_vis = 0.0
    small_card_min_pt = 999.0

    for si, sh_obj in enumerate(shapes):
        if si == t_idx:
            continue
        is_footer = (sh_obj["y"] is not None and sh_obj["y"] >= 0.89 and not sh_obj["tbl"])
        if is_footer:
            continue
        is_nav = (
            sh_obj["y"] is not None and sh_obj["y"] < 0.11
            and sh_obj["x"] is not None and sh_obj["x"] > 0.55
            and sum(len(pt) for pt, _, _ in sh_obj["paras"]) <= 8
        )
        if is_nav:
            continue
        body_boxes += 1
        for pt, runs, _lv in sh_obj["paras"]:
            pv = _visual_char_len(pt)
            for t, sz, _bld in runs:
                wc = _visual_char_len(t)
                if wc > 0:
                    body_pairs.append((sz, wc))
                    if pv >= 16:
                        prose_pairs.append((sz, wc))
                    if not sh_obj["tbl"] and not sh_obj.get("in_group") and sz <= 12.5:
                        small_card_vis += wc
                        small_card_min_pt = min(small_card_min_pt, sz)
            if not sh_obj["tbl"]:
                all_b = all(b for _, _, b in runs)
                mx_s = max(sz for _, sz, _ in runs)
                if (
                    sh_obj["y"] is not None and 0.10 <= sh_obj["y"] <= 0.23
                    and sh_obj["w"] is not None and sh_obj["w"] >= 0.38
                    and 6 <= pv <= 50 and all_b
                ):
                    top_sub_layers += 1
                elif (
                    sh_obj["w"] is not None and sh_obj["w"] >= 0.22
                    and 5 <= pv <= 34 and all_b and not pt.endswith(("。", ".", "；", ";"))
                ):
                    sec_hdr_boxes += 1
                    sec_hdr_sizes.add(int(round(mx_s)))
                if COLON_LEAD_RX.match(pt) and (runs[0][2] or len(runs) >= 2):
                    colon_leads += 1

    body_med = _weighted_percentile(body_pairs, 0.50) if body_pairs else 18.0
    prose_med = _weighted_percentile(prose_pairs, 0.50) if prose_pairs else body_med
    heading_stack = (
        (top_sub_layers >= 1 and sec_hdr_boxes >= 3)
        or (sec_hdr_boxes >= 5)
        or (len(sec_hdr_sizes) >= 2 and sec_hdr_boxes >= 3 and (top_sub_layers >= 1 or colon_leads >= 2))
    )
    is_heading_overload = heading_stack and (tot_vis >= 180 or body_boxes >= 10)
    timing = root.find("p:timing", NS)
    has_anim = timing is not None and (
        bool(timing.findall(".//p:bldP", NS)) or len(timing.findall(".//p:par", NS)) > 3
    )

    return {
        "vis_chars": tot_vis,
        "cjk_chars": cjk_cnt_nf,
        "en_words": en_word_cnt,
        "zh_units": zh_units,
        "title_raw": title_raw.strip(),
        "title_norm": title_norm,
        "title_pt": t_sz if t_idx >= 0 else None,
        "body_pairs": body_pairs,
        "body_med_pt": round(body_med, 1),
        "prose_med_pt": round(prose_med, 1),
        "body_boxes": body_boxes,
        "small_card_vis": round(small_card_vis, 1),
        "small_card_min_pt": round(small_card_min_pt, 1) if small_card_vis > 0 else None,
        "is_heading_overload": is_heading_overload,
        "has_anim": has_anim,
    }


def scan_pptx(pptx_path: Path) -> dict:
    if not pptx_path.exists():
        raise FileNotFoundError(f"找不到 PPT 文件：{pptx_path}")

    with ZipFile(pptx_path) as zf:
        names = set(zf.namelist())
        slide_paths, sw, sh = _slide_paths_in_order(zf)
        total = len(slide_paths)
        if total == 0:
            raise ValueError("PPT 中没有检测到幻灯片。")

        slide_area = max(1, sw * sh)
        sh_in = sh / 914400.0
        scale_to_75 = 7.5 / sh_in if sh_in > 0 else 1.0
        master_tx_sizes = _parse_master_tx_sizes(zf, names)
        layout_size_cache: dict[str, dict[tuple[str, str], dict[int, float]]] = {}
        media_files = [n for n in names if n.startswith("ppt/media/") and not n.endswith("/")]
        image_exts = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tif", ".tiff", ".svg", ".emf", ".wmf"}
        image_media = [n for n in media_files if Path(n).suffix.lower() in image_exts]

        # Pre-cache layout names
        layout_names: dict[str, str] = {}
        for n in names:
            if n.startswith("ppt/slideLayouts/slideLayout") and n.endswith(".xml"):
                try:
                    lr = ET.fromstring(zf.read(n))
                    cs = lr.find("p:cSld", NS)
                    layout_names[n] = (cs.attrib.get("name", "") if cs is not None else "")
                except ET.ParseError:
                    layout_names[n] = ""

        hidden_slides = []
        blank_count = 0
        title_ph_count = 0
        all_sizes: list[int] = []
        fullbleed_img_counter: Counter[str] = Counter()
        fullbleed_slides: dict[str, list[int]] = {}
        total_body_chars = 0
        total_cjk_chars = 0
        total_cn_periods = 0
        total_notes_chars = 0
        notes_cite_tags = 0
        slide_cite_tags = 0
        hand_pg_slides = 0
        hand_pg_mismatches = []
        bottom_bar_slides = []
        large_table_slides = []
        chart_slides = []
        dense_slides = []
        meta_leaks = []
        buzzword_hits = []
        stiff_coinage_hits = []
        long_modifier_hits = []
        unhuman_url_hits = []
        internal_cite_hits = []
        defensive_note_hits = []
        vague_source_stamp_slides = []
        sentence_slides: dict[str, list[int]] = {}
        same_slide_dups = []
        slide_summaries = []
        # S13 readability, bilingual density & multi-slide unpacking accumulators (normalized to 7.5" height)
        all_body_sz_pairs: list[tuple[float, float]] = []
        all_title_pts: list[float] = []
        content_vis_chars: list[float] = []
        content_zh_units: list[int] = []
        content_en_words: list[int] = []
        content_body_boxes: list[int] = []
        content_rd_records: list[dict] = []
        vis_slide_titles: list[str] = []
        vis_cjk_total = 0
        vis_en_total = 0
        theme_scheme, theme_cmap = _parse_theme_colors(zf, names)
        heading_overload_slides: list[dict] = []
        color_block_overload_slides: list[dict] = []
        rainbow_text_slides: list[dict] = []
        prose_rainbow_slide_cnt = 0
        heavy_colored_prose_slide_cnt = 0
        color_body_slide_cnt = 0
        color_prose_slide_cnt = 0
        tot_color_body_chars = 0
        tot_color_chrom_chars = 0
        deck_text_hue_chars: Counter[str] = Counter()
        bloated_outline_slides: list[dict] = []
        small_card_text_slides: list[dict] = []
        cramped_footer_slides: list[dict] = []
        large_diagram_image_slides: list[dict] = []
        baked_page_image_slides: list[dict] = []
        anim_slide_count = 0
        visible_slide_count = 0
        content_slide_count = 0

        for idx, spath in enumerate(slide_paths, start=1):
            root = ET.fromstring(zf.read(spath))
            is_hidden = root.attrib.get("show") == "0"
            if is_hidden:
                hidden_slides.append(idx)

            srels = _read_rels(zf, spath)
            layout_name = ""
            layout_path = ""
            notes_path = None
            has_chart = False
            slide_img_targets = set()

            for rid, (rtype, tgt) in srels.items():
                if rtype.endswith("/slideLayout"):
                    layout_path = tgt
                    layout_name = layout_names.get(tgt, "")
                elif rtype.endswith("/notesSlide"):
                    notes_path = tgt
                elif rtype.endswith("/chart"):
                    has_chart = True
                elif rtype.endswith("/image"):
                    slide_img_targets.add(tgt)
                elif rtype.endswith("/hyperlink") and UNHUMAN_URL_RX.search(tgt):
                    unhuman_url_hits.append({"slide": idx, "where": "hyperlink_rel", "match": tgt[:80]})

            if not is_hidden:
                visible_slide_count += 1
                if layout_path not in layout_size_cache:
                    layout_size_cache[layout_path] = _parse_layout_ph_sizes(zf, names, layout_path)
                rd = _analyze_slide_readability(
                    root, sw, sh, scale_to_75, master_tx_sizes, layout_size_cache[layout_path]
                )
                vis_cjk_total += rd["cjk_chars"]
                vis_en_total += rd["en_words"]
                vis_slide_titles.append(rd["title_norm"])
                if rd["has_anim"]:
                    anim_slide_count += 1
                if idx > 1 and rd["vis_chars"] >= 15:
                    content_slide_count += 1
                    content_vis_chars.append(rd["vis_chars"])
                    content_zh_units.append(rd["zh_units"])
                    content_en_words.append(rd["en_words"])
                    content_body_boxes.append(rd["body_boxes"])
                    all_body_sz_pairs.extend(rd["body_pairs"])
                    if rd["title_pt"] is not None:
                        all_title_pts.append(rd["title_pt"])
                    content_rd_records.append({
                        "slide": idx,
                        "prose_med_pt": rd["prose_med_pt"],
                        "vis_chars": round(rd["vis_chars"]),
                        "zh_units": rd["zh_units"],
                        "en_words": rd["en_words"],
                    })
                    if rd["is_heading_overload"]:
                        heading_overload_slides.append({
                            "slide": idx,
                            "body_boxes": rd["body_boxes"],
                            "vis_chars": round(rd["vis_chars"]),
                            "zh_units": rd["zh_units"],
                            "en_words": rd["en_words"],
                        })
                    if rd["small_card_vis"] >= 12.0:
                        small_card_text_slides.append({
                            "slide": idx,
                            "min_pt": rd["small_card_min_pt"],
                            "chars": round(rd["small_card_vis"]),
                        })
                if idx <= 4 and OUTLINE_TITLE_RX.search(rd["title_raw"]):
                    is_en_outline = rd["cjk_chars"] < 10 and rd["en_words"] >= 45
                    is_zh_outline = rd["cjk_chars"] >= 10 and rd["zh_units"] >= 120
                    if is_zh_outline or is_en_outline or rd["body_boxes"] >= 12:
                        bloated_outline_slides.append({
                            "slide": idx,
                            "title": rd["title_raw"][:24],
                            "zh_units": rd["zh_units"],
                            "en_words": rd["en_words"],
                            "body_boxes": rd["body_boxes"],
                        })

            if re.search(r"(blank|空白)", layout_name, re.IGNORECASE):
                blank_count += 1
            if has_chart:
                chart_slides.append(idx)

            # Check title placeholder
            has_title_ph = False
            for ph in root.findall(".//p:ph", NS):
                ptype = ph.attrib.get("type", "")
                if ptype in ("title", "ctrTitle"):
                    has_title_ph = True
                    break
            if has_title_ph:
                title_ph_count += 1

            # Check full-bleed images (S1) & large static raster images (G1/S1 editability check)
            max_diag_area_pct = 0.0
            sum_large_img_pct = 0.0
            for pic in root.findall(".//p:pic", NS):
                blip = pic.find(".//a:blip", NS)
                xfrm = pic.find(".//p:spPr/a:xfrm", NS)
                if blip is not None and xfrm is not None:
                    emb = blip.attrib.get(f"{{{NS['r']}}}embed", "")
                    ext = xfrm.find("a:ext", NS)
                    if emb in srels and ext is not None:
                        cx = int(ext.attrib.get("cx", "0"))
                        cy = int(ext.attrib.get("cy", "0"))
                        ar = (cx * cy) / slide_area
                        if ar >= 0.85:
                            img_t = srels[emb][1]
                            fullbleed_img_counter[img_t] += 1
                            fullbleed_slides.setdefault(img_t, []).append(idx)
                        elif not is_hidden and idx > 1 and ar >= 0.25:
                            apct = round(ar * 100.0, 1)
                            max_diag_area_pct = max(max_diag_area_pct, apct)
                            sum_large_img_pct += apct
            if max_diag_area_pct > 0.0:
                cur_zh = rd["zh_units"] if (not is_hidden) else 0
                cur_en = rd["en_words"] if (not is_hidden) else 0
                large_diagram_image_slides.append({"slide": idx, "area_pct": max_diag_area_pct, "zh_units": cur_zh})
                # High-suspicion non-editable baked content slide: large raster image(s) covering >=50% area while native slide text is minimal
                if sum_large_img_pct >= 50.0 and cur_zh < 60 and cur_en < 25:
                    baked_page_image_slides.append({"slide": idx, "area_pct": round(sum_large_img_pct, 1), "zh_units": cur_zh})

            # Check top-level non-white filled color blocks (S9/E1/C2, excluding grouped vector maps)
            if not is_hidden and idx > 1:
                sp_tree_top = root.find("p:cSld/p:spTree", NS)
                if sp_tree_top is not None:
                    cb_cnt = 0
                    cb_area = 0.0
                    for sp_top in sp_tree_top.findall("p:sp", NS):
                        if not _is_nonwhite_solid_fill(sp_top):
                            continue
                        xf = sp_top.find("p:spPr/a:xfrm", NS)
                        if xf is None:
                            continue
                        ex = xf.find("a:ext", NS)
                        if ex is None:
                            continue
                        w_f = int(ex.attrib.get("cx", "0")) / sw
                        h_f = int(ex.attrib.get("cy", "0")) / sh
                        ar_f = w_f * h_f
                        if w_f < 0.015 or h_f < 0.015 or ar_f < 0.012 or ar_f >= 0.80:
                            continue
                        cb_cnt += 1
                        cb_area += ar_f
                    if cb_cnt >= 5 or (cb_cnt >= 4 and cb_area >= 0.30):
                        color_block_overload_slides.append({
                            "slide": idx,
                            "blocks": cb_cnt,
                            "area_pct": round(cb_area * 100.0, 1),
                        })

            # Check body & prose text-color restraint (S9/E1/E3)
            if not is_hidden and idx > 1:
                fc = _analyze_slide_font_colors(root, sh, theme_scheme, theme_cmap)
                tot_color_body_chars += fc["body_chars"]
                tot_color_chrom_chars += fc["body_chrom"]
                deck_text_hue_chars.update(fc["body_hues"])
                if fc["body_chars"] >= 15:
                    color_body_slide_cnt += 1
                    sig_bh = sorted(
                        (f for f, c in fc["body_hues"].items() if c >= 4),
                        key=lambda k: -fc["body_hues"][k],
                    )
                    if len(sig_bh) >= 3:
                        rainbow_text_slides.append({
                            "slide": idx,
                            "hues": sig_bh,
                            "chrom_pct": round(100.0 * fc["body_chrom"] / fc["body_chars"], 1),
                        })
                if fc["prose_chars"] >= 15:
                    color_prose_slide_cnt += 1
                    sig_ph = [f for f, c in fc["prose_hues"].items() if c >= 4]
                    if len(sig_ph) >= 3:
                        prose_rainbow_slide_cnt += 1
                    if fc["prose_chars"] >= 20 and (fc["prose_chrom"] / fc["prose_chars"]) >= 0.50:
                        heavy_colored_prose_slide_cnt += 1

            # Check shapes: bottom bars (S7), hand-typed page numbers (S5), cramped wrapping footers (C2/C4)
            has_bottom_bar = False
            has_cramped_footer = False
            hand_num_found = None
            for sp in root.findall(".//p:sp", NS):
                xfrm = sp.find("p:spPr/a:xfrm", NS)
                sp_paras, _ = _extract_text_runs(sp)
                sp_txt = " ".join(sp_paras).strip()
                has_sldnum_fld = any(
                    fld.attrib.get("type") == "slidenum" for fld in sp.findall(".//a:fld", NS)
                )
                if xfrm is not None:
                    off = xfrm.find("a:off", NS)
                    ext = xfrm.find("a:ext", NS)
                    if off is not None and ext is not None:
                        x = int(off.attrib.get("x", "0"))
                        y = int(off.attrib.get("y", "0"))
                        cx = int(ext.attrib.get("cx", "0"))
                        cy = int(ext.attrib.get("cy", "0"))
                        # Bottom strip / callout bar (S7): filled/bordered banner OR callout-zone bar (exclude transparent <=12.5pt source footnotes at y>=0.91)
                        if y / sh >= 0.78 and cx / sw >= 0.55 and cy / sh <= 0.18 and sp_txt:
                            sp_pr_el = sp.find("p:spPr", NS)
                            has_fill_or_border = _is_nonwhite_solid_fill(sp) or (
                                sp_pr_el is not None and sp_pr_el.find("a:ln/a:solidFill", NS) is not None
                            )
                            _, sp_szs = _extract_text_runs(sp)
                            sp_max_pt = (max(sp_szs) / 100.0 * scale_to_75) if sp_szs else 14.0
                            is_plain_source_footer = (
                                not has_fill_or_border and (y / sh) >= 0.91 and (cy / sh) <= 0.065 and sp_max_pt <= 12.5
                            )
                            if not is_plain_source_footer:
                                has_bottom_bar = True
                        # Narrow bottom footer likely wrapping into 2+ lines and cramping canvas
                        if (
                            not is_hidden and idx > 1 and sp_txt and not has_sldnum_fld
                            and 0.86 <= (y / sh) <= 0.96 and (cy / sh) <= 0.10
                            and 0.20 <= (cx / sw) <= 0.56
                        ):
                            f_zh = len(CJK_CHAR_RX.findall(sp_txt)) + len(EN_WORD_RX.findall(sp_txt)) + len(NUM_TOKEN_RX.findall(sp_txt))
                            f_en = len(EN_WORD_RX.findall(sp_txt))
                            if f_zh >= 28 or f_en >= 14 or len(sp_paras) >= 2:
                                has_cramped_footer = True
                        # Corner small integer without slidenum field
                        if (
                            not has_sldnum_fld
                            and re.fullmatch(r"\d{1,3}", sp_txt)
                            and (y / sh >= 0.82 or y / sh <= 0.12)
                            and cx / sw <= 0.15
                        ):
                            val = int(sp_txt)
                            if 1 <= val <= max(total + 50, 200):
                                hand_num_found = val

            if has_bottom_bar:
                bottom_bar_slides.append(idx)
            if has_cramped_footer:
                cramped_footer_slides.append(idx)
            if hand_num_found is not None:
                hand_pg_slides += 1
                if hand_num_found != idx:
                    hand_pg_mismatches.append({"slide": idx, "printed": hand_num_found})

            # Check large tables (S8)
            for gf in root.findall(".//p:graphicFrame", NS):
                tbl = gf.find(".//a:tbl", NS)
                if tbl is None:
                    continue
                rows = tbl.findall("a:tr", NS)
                xfrm = gf.find("p:xfrm", NS)
                area_ratio = 0.0
                if xfrm is not None:
                    ext = xfrm.find("a:ext", NS)
                    if ext is not None:
                        area_ratio = (int(ext.attrib.get("cx", "0")) * int(ext.attrib.get("cy", "0"))) / slide_area
                if len(rows) >= 8 or area_ratio >= 0.25:
                    large_table_slides.append({"slide": idx, "rows": len(rows), "area_pct": round(area_ratio * 100, 1)})
                    break

            # Slide text & font sizes
            paras, sizes = _extract_text_runs(root)
            all_sizes.extend(sizes)
            body_text = "\n".join(paras)
            body_len = len(re.sub(r"\s+", "", body_text))
            cjk_cnt = len(re.findall(r"[\u4e00-\u9fff]", body_text))
            cn_per = body_text.count("。")
            total_body_chars += body_len
            total_cjk_chars += cjk_cnt
            total_cn_periods += cn_per
            slide_cite_tags += len(re.findall(r"\[S\d+\]", body_text))

            if body_len >= 600:
                dense_slides.append({"slide": idx, "chars": body_len})

            # Meta-text / placeholder leaks
            for pat in META_LEAK_PATTERNS:
                m = re.search(pat, body_text)
                if m:
                    meta_leaks.append({"slide": idx, "match": m.group(0)})
            if any(p.strip() in ("……", "...", "——") for p in paras):
                meta_leaks.append({"slide": idx, "match": "standalone_ellipsis_placeholder"})

            # Buzzwords & S12 stiff AI coinages / long modifier chains
            for bw in BUZZWORD_PATTERNS:
                if bw in body_text:
                    buzzword_hits.append({"slide": idx, "term": bw})
            for sc in STIFF_COINAGE_PATTERNS:
                if sc in body_text:
                    stiff_coinage_hits.append({"slide": idx, "term": sc})
            for m in LONG_MODIFIER_RX.finditer(body_text):
                long_modifier_hits.append({"slide": idx, "match": m.group(0)[:50]})

            # S11: Non-human URLs/syntax, internal-file citations, defensive notes, vague source stamps
            for m in UNHUMAN_URL_RX.finditer(body_text):
                unhuman_url_hits.append({"slide": idx, "where": "slide_text", "match": m.group(0)[:80]})
            for m in INTERNAL_CITE_RX.finditer(body_text):
                internal_cite_hits.append({"slide": idx, "match": m.group(0)[:80]})
            for m in DEFENSIVE_NOTE_RX.finditer(body_text):
                defensive_note_hits.append({"slide": idx, "match": m.group(0)[:80]})
            if any(VAGUE_SOURCE_STAMP_RX.search(p) for p in paras):
                vague_source_stamp_slides.append(idx)

            # Verbatim sentence repetition across slides & duplicate lines within slide
            norm_lines = [re.sub(r"\s+", " ", p).strip() for p in paras if len(re.sub(r"\s+", "", p)) >= 20]
            seen_local = Counter(norm_lines)
            for ln, cnt in seen_local.items():
                if cnt >= 2:
                    same_slide_dups.append({"slide": idx, "count": cnt, "text": ln[:60]})
            for ln in set(norm_lines):
                sentence_slides.setdefault(ln, []).append(idx)

            # Speaker notes
            notes_len = 0
            if notes_path and notes_path in names:
                nroot = ET.fromstring(zf.read(notes_path))
                nparas, _ = _extract_text_runs(nroot)
                ntext = "\n".join(nparas)
                notes_len = len(re.sub(r"\s+", "", ntext))
                total_notes_chars += notes_len
                notes_cite_tags += len(re.findall(r"\[S\d+\]", ntext))

            title_guess = paras[0][:50] if paras else ""
            slide_summaries.append({
                "slide": idx,
                "hidden": idx in hidden_slides,
                "layout": layout_name,
                "body_chars": body_len,
                "notes_chars": notes_len,
                "images": len(slide_img_targets),
                "has_chart": has_chart,
                "title_preview": title_guess,
            })

    # Aggregate metrics
    blank_pct = round(100.0 * blank_count / total, 1)
    title_ph_pct = round(100.0 * title_ph_count / total, 1)
    qpt_cnt = sum(1 for s in all_sizes if s % 100 in (25, 75))
    quarter_pt_pct = round(100.0 * qpt_cnt / len(all_sizes), 1) if all_sizes else 0.0
    tiny_font_pct = round(100.0 * sum(1 for s in all_sizes if s < 1000) / len(all_sizes), 1) if all_sizes else 0.0
    notes_ratio = round(total_notes_chars / max(1, total_body_chars), 2)
    cn_period_per_1k = round(1000.0 * total_cn_periods / total_cjk_chars, 1) if total_cjk_chars >= 100 else None
    bottom_bar_pct = round(100.0 * len(bottom_bar_slides) / total, 1)
    large_table_pct = round(100.0 * len(large_table_slides) / total, 1)
    chart_pct = round(100.0 * len(chart_slides) / total, 1)
    hand_pg_pct = round(100.0 * hand_pg_slides / total, 1)
    hand_pg_mismatch_pct = round(100.0 * len(hand_pg_mismatches) / hand_pg_slides, 1) if hand_pg_slides else 0.0

    top_fb_img, top_fb_cnt = fullbleed_img_counter.most_common(1)[0] if fullbleed_img_counter else (None, 0)
    top_fb_pct = round(100.0 * top_fb_cnt / total, 1)
    non_bg_media = max(0, len(image_media) - (1 if top_fb_img and top_fb_pct >= 50.0 else 0))

    repeated_boilerplate = [
        {"slides": sls, "count": len(sls), "text": txt[:70]}
        for txt, sls in sentence_slides.items()
        if len(sls) >= 3
    ]
    repeated_boilerplate.sort(key=lambda x: -x["count"])

    # Suggested S1-S13 preliminary flags (human/visual review always confirms final levels!)
    vague_stamp_pct = round(100.0 * len(vague_source_stamp_slides) / total, 1)
    s11_total = len(unhuman_url_hits) + len(internal_cite_hits) + len(defensive_note_hits)

    # S13 readability, bilingual density & multi-slide unpacking aggregates (normalized to 7.5" canvas)
    cs_cnt = max(1, content_slide_count)
    cjk_lang_ratio = vis_cjk_total / max(1, vis_cjk_total + vis_en_total * 2)
    deck_language = "zh" if cjk_lang_ratio >= 0.25 else "en"

    # Consecutive same-title progression rate (excluding static deck-wide headers)
    title_freq = Counter(t for t in vis_slide_titles if t)
    deck_wide_headers = {t for t, c in title_freq.items() if c > max(4, visible_slide_count * 0.45)}
    clean_titles = ["" if t in deck_wide_headers else t for t in vis_slide_titles]
    same_title_group_idx: set[int] = set()
    for ti in range(1, len(clean_titles)):
        if clean_titles[ti] and clean_titles[ti] == clean_titles[ti - 1]:
            same_title_group_idx.add(ti - 1)
            same_title_group_idx.add(ti)
    same_title_prog_pct = round(100.0 * len(same_title_group_idx) / max(1, visible_slide_count), 1)
    slide_count_tier = "<=25" if visible_slide_count <= 25 else ("26-50" if visible_slide_count <= 50 else ">50")

    tot_bw = sum(w for _, w in all_body_sz_pairs) or 1.0
    title_med_pt = round(statistics.median(all_title_pts), 1) if all_title_pts else None
    body_med_pt = round(_weighted_percentile(all_body_sz_pairs, 0.50), 1) if all_body_sz_pairs else None
    body_p25_pt = round(_weighted_percentile(all_body_sz_pairs, 0.25), 1) if all_body_sz_pairs else None
    body_lt14_pct = round(100.0 * sum(w for s, w in all_body_sz_pairs if s < 14.0) / tot_bw, 1) if all_body_sz_pairs else 0.0
    body_ge18_pct = round(100.0 * sum(w for s, w in all_body_sz_pairs if s >= 18.0) / tot_bw, 1) if all_body_sz_pairs else 0.0

    med_vis_chars = round(statistics.median(content_vis_chars), 0) if content_vis_chars else 0.0
    p90_vis_chars = round(_percentile(content_vis_chars, 0.90), 0) if content_vis_chars else 0.0
    med_zh_units = round(statistics.median(content_zh_units), 0) if content_zh_units else 0.0
    p90_zh_units = round(_percentile([float(x) for x in content_zh_units], 0.90), 0) if content_zh_units else 0.0
    over_250_zh_pct = round(100.0 * sum(1 for x in content_zh_units if x > 250) / cs_cnt, 1)
    over_350_zh_pct = round(100.0 * sum(1 for x in content_zh_units if x >= 350) / cs_cnt, 1)

    med_en_words = round(statistics.median(content_en_words), 0) if content_en_words else 0.0
    p90_en_words = round(_percentile([float(x) for x in content_en_words], 0.90), 0) if content_en_words else 0.0
    over_80_en_pct = round(100.0 * sum(1 for x in content_en_words if x > 80) / cs_cnt, 1)
    over_100_en_pct = round(100.0 * sum(1 for x in content_en_words if x >= 100) / cs_cnt, 1)

    # Language-aware per-slide small-dense & word-overload lists
    small_dense_slides: list[dict] = []
    word_overload_slides: list[dict] = []
    for rec in content_rd_records:
        pm = rec["prose_med_pt"]
        if deck_language == "en":
            is_sd = (pm < 14.0 and rec["en_words"] >= 55) or (pm <= 12.5 and rec["en_words"] >= 40)
            if rec["en_words"] > 80:
                word_overload_slides.append({"slide": rec["slide"], "count": rec["en_words"], "unit": "words"})
        else:
            is_sd = (pm < 14.0 and rec["zh_units"] >= 150) or (pm <= 12.5 and rec["zh_units"] >= 110)
            if rec["zh_units"] >= 350:
                word_overload_slides.append({"slide": rec["slide"], "count": rec["zh_units"], "unit": "zh"})
        if is_sd:
            small_dense_slides.append({
                "slide": rec["slide"],
                "prose_med_pt": pm,
                "count": rec["en_words"] if deck_language == "en" else rec["zh_units"],
                "unit": "words" if deck_language == "en" else "zh",
            })

    med_body_boxes = round(statistics.median(content_body_boxes), 1) if content_body_boxes else 0.0
    small_dense_pct = round(100.0 * len(small_dense_slides) / cs_cnt, 1)
    heading_overload_pct = round(100.0 * len(heading_overload_slides) / cs_cnt, 1)
    color_block_overload_pct = round(100.0 * len(color_block_overload_slides) / cs_cnt, 1)
    body_chrom_text_pct = round(100.0 * tot_color_chrom_chars / max(1, tot_color_body_chars), 1)
    body_neutral_text_pct = round(100.0 - body_chrom_text_pct, 1) if tot_color_body_chars else 100.0
    rainbow_text_pct = round(100.0 * len(rainbow_text_slides) / max(1, color_body_slide_cnt), 1)
    prose_rainbow_pct = round(100.0 * prose_rainbow_slide_cnt / max(1, color_prose_slide_cnt), 1)
    heavy_colored_prose_pct = round(100.0 * heavy_colored_prose_slide_cnt / max(1, color_prose_slide_cnt), 1)
    deck_major_text_hues = [
        f for f, c in deck_text_hue_chars.most_common()
        if tot_color_body_chars and (c / tot_color_body_chars) >= 0.02
    ]
    rainbow_s9_red = (
        (rainbow_text_pct >= 35.0 and prose_rainbow_pct >= 30.0 and len(rainbow_text_slides) >= 4)
        or (rainbow_text_pct >= 30.0 and prose_rainbow_pct >= 20.0 and len(rainbow_text_slides) >= 4 and body_chrom_text_pct >= 50.0)
    )
    rainbow_s9_warn = (
        (rainbow_text_pct >= 15.0 and len(rainbow_text_slides) >= 3)
        or (body_chrom_text_pct >= 38.0 and len(deck_major_text_hues) >= 3 and heavy_colored_prose_pct >= 25.0)
    )
    small_card_text_pct = round(100.0 * len(small_card_text_slides) / cs_cnt, 1)
    anim_pct = round(100.0 * anim_slide_count / max(1, visible_slide_count), 1)

    if deck_language == "en":
        text_wall_red = (over_100_en_pct >= 35.0 and med_en_words >= 80) or (over_80_en_pct >= 50.0 and med_en_words >= 70)
        text_wall_warn = over_80_en_pct >= 25.0 and med_en_words >= 55
        heading_density_ok = med_en_words >= 60
    else:
        text_wall_red = (
            (over_350_zh_pct >= 45.0 and med_zh_units >= 330)
            or (over_250_zh_pct >= 65.0 and med_zh_units >= 290 and same_title_prog_pct < 15.0 and visible_slide_count <= 30)
        )
        text_wall_warn = (
            (over_350_zh_pct >= 25.0 and med_zh_units >= 260)
            or (over_250_zh_pct >= 55.0 and same_title_prog_pct < 15.0)
        )
        heading_density_ok = med_zh_units >= 180

    s_hints = {}
    s_hints["S1"] = (
        2
        if ((top_fb_pct >= 50.0 and non_bg_media <= 5) or len(baked_page_image_slides) >= 4)
        else (1 if (top_fb_pct >= 30.0 or len(baked_page_image_slides) >= 2) else 0)
    )
    s_hints["S2"] = 2 if (blank_pct >= 80.0 and title_ph_pct <= 10.0) else (1 if blank_pct >= 50.0 else 0)
    s_hints["S3"] = 2 if quarter_pt_pct >= 30.0 else (1 if quarter_pt_pct >= 10.0 else 0)
    s_hints["S4"] = 2 if notes_ratio >= 5.0 else (1 if notes_ratio >= 2.0 else 0)
    s_hints["S5"] = 2 if (hand_pg_pct >= 30.0 and hand_pg_mismatch_pct > 50.0) else (1 if len(hand_pg_mismatches) >= 2 else 0)
    s_hints["S6"] = 2 if (notes_cite_tags >= 10 and slide_cite_tags == 0) else (1 if notes_cite_tags >= 5 and slide_cite_tags < notes_cite_tags / 3 else 0)
    s_hints["S7"] = 2 if bottom_bar_pct >= 60.0 else (1 if bottom_bar_pct >= 35.0 else 0)
    s_hints["S8"] = 2 if ((large_table_pct >= 25.0 and non_bg_media <= 5) or (chart_pct >= 20.0 and non_bg_media <= 3)) else (1 if (non_bg_media <= 5 and total >= 15) else 0)
    s_hints["S9"] = (
        2
        if (
            len(buzzword_hits) >= 4
            or (color_block_overload_pct >= 40.0 and len(color_block_overload_slides) >= 4)
            or rainbow_s9_red
        )
        else (
            1
            if (
                len(buzzword_hits) >= 1
                or (color_block_overload_pct >= 20.0 and len(color_block_overload_slides) >= 2)
                or rainbow_s9_warn
            )
            else 0
        )
    )
    s_hints["S10"] = 2 if (len(repeated_boilerplate) >= 2 or len(same_slide_dups) >= 2 or any("被裁掉" in m["match"] or "口径都记在备注" in m["match"] for m in meta_leaks)) else (1 if repeated_boilerplate or same_slide_dups else 0)
    s_hints["S11"] = (
        2
        if (
            len(unhuman_url_hits) >= 2
            or len(internal_cite_hits) >= 3
            or len(defensive_note_hits) >= 2
            or (vague_stamp_pct >= 40.0 and len(vague_source_stamp_slides) >= 5)
            or s11_total >= 3
        )
        else (1 if (s11_total >= 1 or (vague_stamp_pct >= 25.0 and len(vague_source_stamp_slides) >= 3)) else 0)
    )
    s_hints["S12"] = (
        2
        if (len(stiff_coinage_hits) >= 4 or (len(stiff_coinage_hits) >= 2 and len(long_modifier_hits) >= 2))
        else (1 if (len(stiff_coinage_hits) >= 1 or len(long_modifier_hits) >= 2) else 0)
    )
    s_hints["S13"] = (
        2
        if (
            (small_dense_pct >= 35.0 and body_ge18_pct < 20.0)
            or (small_dense_pct >= 50.0 and body_med_pt is not None and body_med_pt <= 13.0)
            or text_wall_red
        )
        else (
            1
            if (
                small_dense_pct >= 20.0
                or text_wall_warn
                or (heading_overload_pct >= 30.0 and heading_density_ok)
                or (body_lt14_pct >= 40.0 and body_ge18_pct < 25.0)
            )
            else 0
        )
    )

    # Stratified sampling recommendation
    if total <= 35:
        rec_mode = "full"
        sample_slides = list(range(1, total + 1))
    else:
        rec_mode = "sample"
        picks = {1, 2, total - 1, total}
        for frac in (0.15, 0.28, 0.42, 0.56, 0.70, 0.84):
            picks.add(max(1, min(total, round(total * frac))))
        if dense_slides:
            picks.add(max(dense_slides, key=lambda x: x["chars"])["slide"])
        if large_table_slides:
            picks.add(large_table_slides[0]["slide"])
        if chart_slides:
            picks.add(chart_slides[0])
        sample_slides = sorted(picks)[:12]

    s1_6_red_hint = sum(1 for k in ("S1", "S2", "S3", "S4", "S5", "S6") if s_hints[k] == 2)
    s7_13_red_hint = sum(1 for k in ("S7", "S8", "S9", "S10", "S11", "S12", "S13") if s_hints[k] == 2)

    return {
        "file": str(pptx_path),
        "total_slides": total,
        "visible_slides": visible_slide_count,
        "hidden_slides": hidden_slides,
        "deck_language": deck_language,
        "metrics": {
            "unique_image_media": len(image_media),
            "non_bg_image_media": non_bg_media,
            "top_fullbleed_bg": top_fb_img,
            "top_fullbleed_bg_pct": top_fb_pct,
            "blank_layout_pct": blank_pct,
            "title_placeholder_pct": title_ph_pct,
            "quarter_pt_font_pct": quarter_pt_pct,
            "tiny_font_under_10pt_pct": tiny_font_pct,
            "deck_language": deck_language,
            "visible_slides": visible_slide_count,
            "slide_count_tier": slide_count_tier,
            "same_title_progression_pct": same_title_prog_pct,
            "title_median_pt": title_med_pt,
            "body_median_pt": body_med_pt,
            "body_p25_pt": body_p25_pt,
            "body_under_14pt_pct": body_lt14_pct,
            "body_ge_18pt_pct": body_ge18_pct,
            "median_zh_units_per_slide": med_zh_units,
            "p90_zh_units_per_slide": p90_zh_units,
            "over_250_zh_pct": over_250_zh_pct,
            "over_350_zh_pct": over_350_zh_pct,
            "median_en_words_per_slide": med_en_words,
            "p90_en_words_per_slide": p90_en_words,
            "over_80_en_words_pct": over_80_en_pct,
            "over_100_en_words_pct": over_100_en_pct,
            "median_chars_per_slide": med_vis_chars,
            "p90_chars_per_slide": p90_vis_chars,
            "median_body_boxes_per_slide": med_body_boxes,
            "small_dense_slide_pct": small_dense_pct,
            "heading_overload_slide_pct": heading_overload_pct,
            "color_block_overload_slide_pct": color_block_overload_pct,
            "body_neutral_text_pct": body_neutral_text_pct,
            "body_chromatic_text_pct": body_chrom_text_pct,
            "rainbow_text_slide_pct": rainbow_text_pct,
            "prose_rainbow_slide_pct": prose_rainbow_pct,
            "heavy_colored_prose_slide_pct": heavy_colored_prose_pct,
            "deck_major_text_hues": deck_major_text_hues,
            "small_card_text_slide_pct": small_card_text_pct,
            "cramped_footer_slides_count": len(cramped_footer_slides),
            "large_diagram_image_slides_count": len(large_diagram_image_slides),
            "baked_page_image_slides_count": len(baked_page_image_slides),
            "progressive_anim_pct": anim_pct,
            "total_body_chars": total_body_chars,
            "total_notes_chars": total_notes_chars,
            "notes_body_ratio": notes_ratio,
            "cn_period_per_1k_cjk": cn_period_per_1k,
            "hand_typed_pagenum_pct": hand_pg_pct,
            "hand_typed_pagenum_mismatch_pct": hand_pg_mismatch_pct,
            "notes_cite_tags": notes_cite_tags,
            "slide_cite_tags": slide_cite_tags,
            "bottom_bar_pct": bottom_bar_pct,
            "large_table_pct": large_table_pct,
            "native_chart_pct": chart_pct,
            "vague_source_stamp_pct": vague_stamp_pct,
        },
        "signal_hints": s_hints,
        "risk_summary": {
            "s1_6_process_red_hints": s1_6_red_hint,
            "s7_13_ai_flavor_red_hints": s7_13_red_hint,
            "v4_process_warning": s1_6_red_hint >= 2,
            "zero_period_warning": cn_period_per_1k == 0.0,
            "robotic_period_warning": (cn_period_per_1k is not None and cn_period_per_1k >= 25.0),
            "word_overload_warning": text_wall_red or text_wall_warn,
        },
        "findings": {
            "meta_leaks_or_placeholders": meta_leaks[:20],
            "buzzword_hits": buzzword_hits[:15],
            "stiff_coinage_hits": stiff_coinage_hits[:25],
            "long_modifier_hits": long_modifier_hits[:15],
            "small_dense_slides": small_dense_slides[:20],
            "small_card_text_slides": small_card_text_slides[:20],
            "word_overload_slides": word_overload_slides[:20],
            "heading_overload_slides": heading_overload_slides[:20],
            "color_block_overload_slides": color_block_overload_slides[:20],
            "rainbow_text_slides": rainbow_text_slides[:20],
            "bloated_outline_slides": bloated_outline_slides[:5],
            "cramped_footer_slides": cramped_footer_slides[:20],
            "large_diagram_image_slides": large_diagram_image_slides[:20],
            "baked_page_image_slides": baked_page_image_slides[:20],
            "unhuman_urls_or_syntax": unhuman_url_hits[:15],
            "internal_workflow_citations": internal_cite_hits[:15],
            "defensive_meta_notes": defensive_note_hits[:15],
            "vague_source_stamp_slides": vague_source_stamp_slides[:20],
            "repeated_boilerplate": repeated_boilerplate[:10],
            "same_slide_duplicates": same_slide_dups[:10],
            "dense_slides_over_600_chars": dense_slides[:10],
            "large_table_slides": large_table_slides[:10],
            "hand_pagenum_mismatches": hand_pg_mismatches[:15],
        },
        "recommended_review": {
            "mode": rec_mode,
            "sample_slides": sample_slides,
        },
        "slides": slide_summaries,
    }


def format_scan_summary(res: dict) -> str:
    m = res["metrics"]
    sh = res["signal_hints"]
    rs = res["risk_summary"]
    f = res["findings"]
    lang = m.get("deck_language", "zh")
    lang_lbl = "英文" if lang == "en" else "中文"
    if lang == "en":
        density_str = (
            f"单页中位 {int(m['median_en_words_per_slide'])}词 / P90 {int(m['p90_en_words_per_slide'])}词"
            f"（>80词 {m['over_80_en_words_pct']}% / ≥100词 {m['over_100_en_words_pct']}%；优秀手工英文多为15–45词）"
        )
    else:
        density_str = (
            f"单页中位 {int(m['median_zh_units_per_slide'])}字 / P90 {int(m['p90_zh_units_per_slide'])}字"
            f"（>250字 {m['over_250_zh_pct']}% / ≥350字 {m['over_350_zh_pct']}%）"
        )
    lines = [
        f"=== PPTX 客观预检报告（v2.6）：{Path(res['file']).name} ===",
        f"语言识别：{lang_lbl} | 可见页数：{res['visible_slides']}（总页 {res['total_slides']}，隐藏 {len(res['hidden_slides'])}）| 连续同题拆页：{m['same_title_progression_pct']}% | 独立图片媒体：{m['unique_image_media']}（非底图：{m['non_bg_image_media']}）",
        f"工序指标：满版单底图 {m['top_fullbleed_bg_pct']}% | Blank {m['blank_layout_pct']}% / 标题占位符 {m['title_placeholder_pct']}% | 四分点字号 {m['quarter_pt_font_pct']}% | 备注/正文 {m['notes_body_ratio']}x | 手打错页码 {len(f['hand_pagenum_mismatches'])}页 | 备注[Sxx] {m['notes_cite_tags']} vs 页面 {m['slide_cite_tags']}",
        f"阅读与控字（折算7.5\"高）：标题中位 {m['title_median_pt']}pt | 正文中位 {m['body_median_pt']}pt（<14pt占 {m['body_under_14pt_pct']}% / ≥18pt占 {m['body_ge_18pt_pct']}%）| {density_str} | 正文框中位 {m['median_body_boxes_per_slide']} | 小字密排页 {m['small_dense_slide_pct']}% | 多级标题重压页 {m['heading_overload_slide_pct']}% | 渐进动画 {m['progressive_anim_pct']}%",
        f"AI味指标：底栏重复 {m['bottom_bar_pct']}% | 满屏色块页 {m['color_block_overload_slide_pct']}% | 字色花哨页 {m['rainbow_text_slide_pct']}%（正文彩字 {m['body_chromatic_text_pct']}%）| 大表占比 {m['large_table_pct']}% | 原生柱图占比 {m['native_chart_pct']}% | 中文句号密度 {m['cn_period_per_1k_cjk']}‰ | 卡片≤12pt页 {m['small_card_text_slide_pct']}% | 笼统出处盖章 {m['vague_source_stamp_pct']}% | 生造黑话 {len(f['stiff_coinage_hits'])}处",
        "预判红灯提示（须结合视觉渲染与逐页默读终审）："
        + " ".join(f"{k}={v}" for k, v in sh.items()),
    ]
    if rs["v4_process_warning"]:
        lines.append("⚠ [V4 高危预警] S1–S6 工序红灯预判 >=2 项，疑似重度非原生 AI 导出！")
    if rs["zero_period_warning"]:
        lines.append("⚠ [D2 预警] 中文正文 0 句号，疑似文档切页碎词堆砌！")
    if rs["robotic_period_warning"]:
        lines.append("⚠ [D2 预警] 中文句号密度 >=25‰，疑似机械句号迎合腔！")
    if rs.get("word_overload_warning"):
        u_lbl = "词" if lang == "en" else "字"
        sample_wo = ", ".join(f"p{x['slide']}({x['count']}{u_lbl})" for x in f["word_overload_slides"][:6])
        lines.append(
            f"⚠ [S13/C3/B2 单页字数超载/硬压页数预警] ({lang_lbl}，同题拆页率 {m['same_title_progression_pct']}%，建议宁多页不挤页拆开展示)：{sample_wo or '多页超档'}"
        )
    if f["small_dense_slides"] and sh.get("S13", 0) >= 1:
        sample_sd = ", ".join(
            f"p{x['slide']}({x['prose_med_pt']}pt/{x['count']}{'词' if x['unit']=='words' else '字'})"
            for x in f["small_dense_slides"][:6]
        )
        lines.append(f"⚠ [S13/C4/C3 字小密排预警] ({len(f['small_dense_slides'])}页)：{sample_sd}")
    if f["heading_overload_slides"] and (sh.get("S13", 0) >= 1 or len(f["heading_overload_slides"]) >= 3):
        sample_ho = ", ".join(
            f"p{x['slide']}({x['body_boxes']}框/{x['en_words'] if lang=='en' else x['zh_units']}{'词' if lang=='en' else '字'})"
            for x in f["heading_overload_slides"][:6]
        )
        lines.append(f"⚠ [S13/D1 多级标题与高密分块预警] ({len(f['heading_overload_slides'])}页)：{sample_ho}")
    if f.get("color_block_overload_slides"):
        sample_cb = ", ".join(f"p{x['slide']}({x['blocks']}块/{x['area_pct']}%)" for x in f["color_block_overload_slides"][:6])
        lines.append(f"⚠ [S9/E1/C2 满屏色块/底色卡片偏多预警] ({len(f['color_block_overload_slides'])}页，建议改纯白底+极细分隔线留白)：{sample_cb}")
    if (
        (m.get("rainbow_text_slide_pct", 0.0) >= 12.0 and len(f.get("rainbow_text_slides", [])) >= 3)
        or (m.get("body_chromatic_text_pct", 0.0) >= 35.0 and len(m.get("deck_major_text_hues", [])) >= 3 and m.get("heavy_colored_prose_slide_pct", 0.0) >= 25.0)
    ):
        sample_rb = ", ".join(
            f"p{x['slide']}({'+'.join(_HUE_ZH.get(h, h) for h in x['hues'][:4])}/{x['chrom_pct']}%)"
            for x in f.get("rainbow_text_slides", [])[:6]
        )
        hues_str = "/".join(_HUE_ZH.get(h, h) for h in m.get("deck_major_text_hues", []))
        lines.append(
            f"⚠ [S9/E1/E3 字色花哨预警] (正文彩字 {m.get('body_chromatic_text_pct')}%，单页≥3色相 {m.get('rainbow_text_slide_pct')}%，主要色相：{hues_str or '多色'}；建议正文回归黑/深灰打底，单页限 1–2 种语义色；代码/公式图例色码除外)：{sample_rb or '多页高彩正文'}"
        )
    if f.get("bloated_outline_slides"):
        sample_ol = ", ".join(
            f"p{x['slide']}「{x['title']}」({x['en_words'] if lang=='en' else x['zh_units']}{'词' if lang=='en' else '字'})"
            for x in f["bloated_outline_slides"]
        )
        lines.append(f"⚠ [B3/D1 目录页冗杂预警] (目录页建议只留简洁一级章标题)：{sample_ol}")
    if f.get("small_card_text_slides"):
        sample_sc2 = ", ".join(f"p{x['slide']}(min {x['min_pt']}pt/{x['chars']}字)" for x in f["small_card_text_slides"][:6])
        lines.append(f"⚠ [C4/S13 卡片/说明含 ≤12pt 小字预警] ({len(f['small_card_text_slides'])}页，建议辅标提至 14–15pt)：{sample_sc2}")
    if f.get("cramped_footer_slides"):
        sample_cf = ", ".join(f"p{s}" for s in f["cramped_footer_slides"][:8])
        lines.append(f"⚠ [C2/C4 局促折行页脚预警] ({len(f['cramped_footer_slides'])}页，建议拉宽压成贴底单行并释放主区边距)：{sample_cf}")
    if f.get("baked_page_image_slides"):
        sample_bk = ", ".join(f"p{x['slide']}({x['area_pct']}%图/{x['zh_units']}原生字)" for x in f["baked_page_image_slides"][:8])
        lines.append(f"⚠ [S1/G1 疑似整页/大半页不可编辑静态图预警] ({len(f['baked_page_image_slides'])}页，仅真实照片/界面截图/证书/论文原图可用位图；若是自绘流程图/架构图/排版图必须改为 PPT 原生可编辑形状与文本框)：{sample_bk}")
    if f.get("large_diagram_image_slides"):
        sample_dg = ", ".join(f"p{x['slide']}({x['area_pct']}%)" for x in f["large_diagram_image_slides"][:8])
        lines.append(f"ℹ [G1/C4 大面积静态图片核查] ({len(f['large_diagram_image_slides'])}页含 ≥25% 面积位图，请确认均为真实照片/界面截图/证书/论文原图而非不可编辑自绘图，且投屏清晰)：{sample_dg}")
    if f["stiff_coinage_hits"]:
        sample_sc = ", ".join(f"p{x['slide']}:{x['term']}" for x in f["stiff_coinage_hits"][:10])
        lines.append(f"⚠ [S12/D2 生造黑话/晦涩词预警] ({len(f['stiff_coinage_hits'])}处)：{sample_sc}")
    if f["long_modifier_hits"]:
        sample_lm = ", ".join(f"p{x['slide']}:「{x['match'][:28]}」" for x in f["long_modifier_hits"][:4])
        lines.append(f"⚠ [S12/D2 长定语绕口句预警] ({len(f['long_modifier_hits'])}处)：{sample_lm}")
    if f["unhuman_urls_or_syntax"]:
        sample_u = ", ".join(f"p{x['slide']}({x['where']}):{x['match'][:40]}" for x in f["unhuman_urls_or_syntax"][:4])
        lines.append(f"⚠ [S11/V3 非人链接或检索源码] ({len(f['unhuman_urls_or_syntax'])}处)：{sample_u}")
    if f["internal_workflow_citations"]:
        sample_i = ", ".join(f"p{x['slide']}:{x['match'][:36]}" for x in f["internal_workflow_citations"][:4])
        lines.append(f"⚠ [S11/F4 内部草稿/底表式出处] ({len(f['internal_workflow_citations'])}处)：{sample_i}")
    if f["defensive_meta_notes"]:
        sample_d = ", ".join(f"p{x['slide']}:{x['match'][:36]}" for x in f["defensive_meta_notes"][:4])
        lines.append(f"⚠ [S11/D2 防审计式反常口径/免责说明] ({len(f['defensive_meta_notes'])}处)：{sample_d}")
    if f["meta_leaks_or_placeholders"]:
        sample_m = ", ".join(f"p{x['slide']}:{x['match']}" for x in f["meta_leaks_or_placeholders"][:6])
        lines.append(f"⚠ [V3/G2 占位或元文本线索] ({len(f['meta_leaks_or_placeholders'])}处)：{sample_m}")
    if f["repeated_boilerplate"]:
        lines.append(f"⚠ [S10/D3 跨页照搬套话] ({len(f['repeated_boilerplate'])}条)：p{f['repeated_boilerplate'][0]['slides']}「{f['repeated_boilerplate'][0]['text']}」")
    if f["same_slide_duplicates"]:
        lines.append(f"⚠ [S10 同页重复条目] ({len(f['same_slide_duplicates'])}处)：p{f['same_slide_duplicates'][0]['slide']}×{f['same_slide_duplicates'][0]['count']}")
    if f["buzzword_hits"]:
        lines.append(f"⚠ [S9/D2 空词预警] ({len(f['buzzword_hits'])}处)：" + ", ".join(f"p{x['slide']}:{x['term']}" for x in f["buzzword_hits"][:6]))
    rec = res["recommended_review"]
    lines.append(f"推荐评审模式：{rec['mode']}（抽检/全评页序：{rec['sample_slides']}）")
    return "\n".join(lines)


# =============================================================================
# SUBCOMMAND: init
# =============================================================================
def new_record(
    rubric: dict,
    genre_key: str,
    page_count: int,
    deck: str,
    mode: str,
    total_slides: int,
    slide_numbers: list[int] | None,
    target: Decimal,
) -> dict:
    if page_count < 1 or page_count > 300:
        raise ValueError("本次评审页数须为 1–300 的正整数。")
    if total_slides < page_count:
        total_slides = page_count
    p_ids, o_ids = active_criteria_ids(rubric, genre_key)
    if slide_numbers is not None:
        if len(slide_numbers) != page_count:
            raise ValueError("--slide-numbers 数量须与 --pages 一致。")
        s_nums = slide_numbers
    else:
        s_nums = list(range(1, page_count + 1))

    return {
        "rubric_version": rubric["version"],
        "deck": deck,
        "genre": genre_key,
        "genre_label": rubric["genres"][genre_key]["label"],
        "mode": mode,
        "total_slides": total_slides,
        "page_count": page_count,
        "target": float(target),
        "vetoes": {vid: {"status": None, "evidence": ""} for vid in rubric["vetoes"]},
        "signals": {sid: {"level": None, "evidence": ""} for sid in rubric["signals"]},
        "overall": {code: {"score": None, "evidence": ""} for code in o_ids},
        "pages": [
            {
                "review_index": i + 1,
                "slide_no": s_nums[i],
                "role": "",
                "items": {code: {"score": None, "evidence": ""} for code in p_ids},
            }
            for i in range(page_count)
        ],
        "changes": [],
    }


# =============================================================================
# SUBCOMMAND: score
# =============================================================================
def _check_dict(val, loc: str, allowed_keys: set[str] | None = None) -> dict:
    if not isinstance(val, dict):
        raise ValueError(f"{loc} 应为 JSON 对象。")
    if allowed_keys is not None:
        unknown = set(val.keys()) - allowed_keys
        if unknown:
            raise ValueError(f"{loc} 含未知字段：{', '.join(sorted(unknown))}")
    return val


def _has_text(val, loc: str) -> bool:
    if not isinstance(val, str):
        raise ValueError(f"{loc} 应为字符串。")
    return bool(val.strip())


def assess(record: dict, rubric: dict) -> dict:
    record = _check_dict(record, "评审记录")
    if record.get("rubric_version") != rubric["version"]:
        raise ValueError(f"rubric_version 须为 {rubric['version']}。")
    genre_key = normalize_genre(str(record.get("genre", "")))
    n = record.get("page_count")
    if type(n) is not int or not 1 <= n <= 300:
        raise ValueError("page_count 须为 1–300 的整数。")
    total_slides = record.get("total_slides", n)
    if type(total_slides) is not int or total_slides < 1:
        raise ValueError("total_slides 须为正整数。")
    target = Decimal(str(record.get("target", rubric["default_target"])))
    if not 0 <= target <= 100:
        raise ValueError("target 须在 0–100 之间。")

    page_ids, overall_ids = active_criteria_ids(rubric, genre_key)
    criteria = rubric["criteria"]
    pending: list[str] = []

    # 1. Vetoes (V1-V4)
    vetoes_raw = _check_dict(record.get("vetoes", {}), "vetoes", set(rubric["vetoes"]))
    blocked_vetoes = []
    for vid in rubric["vetoes"]:
        vobj = _check_dict(vetoes_raw.get(vid, {}), f"vetoes.{vid}")
        st = vobj.get("status")
        if st not in (None, "通过", "阻断"):
            raise ValueError(f"vetoes.{vid}.status 须为 通过 / 阻断 / null。")
        ev_ok = _has_text(vobj.get("evidence", ""), f"vetoes.{vid}.evidence")
        if st == "阻断":
            blocked_vetoes.append({"id": vid, "evidence": vobj.get("evidence", "").strip()})
        if st is None or not ev_ok:
            pending.append(f"vetoes.{vid}")

    # 2. Signals (S1-S13)
    signals_raw = _check_dict(record.get("signals", {}), "signals", set(rubric["signals"]))
    s1_6_red = []
    s7_13_red = []
    s_mild = []
    for sid, sdef in rubric["signals"].items():
        sobj = _check_dict(signals_raw.get(sid, {}), f"signals.{sid}")
        lvl = sobj.get("level")
        if lvl is not None:
            if isinstance(lvl, bool) or not isinstance(lvl, int) or lvl not in (0, 1, 2):
                raise ValueError(f"signals.{sid}.level 须为 0 / 1 / 2 / null。")
        ev_ok = _has_text(sobj.get("evidence", ""), f"signals.{sid}.evidence")
        if lvl is None or (lvl > 0 and not ev_ok):
            pending.append(f"signals.{sid}")
        elif lvl == 2:
            if sdef["category"] == "process":
                s1_6_red.append({"id": sid, "title": sdef["title"], "evidence": sobj.get("evidence", "").strip()})
            else:
                s7_13_red.append({"id": sid, "title": sdef["title"], "evidence": sobj.get("evidence", "").strip()})
        elif lvl == 1:
            s_mild.append(sid)

    warnings = []
    if len(s1_6_red) >= 2 and not any(v["id"] == "V4" for v in blocked_vetoes):
        warnings.append("S1–S6 工序红灯已达 >=2 项，按规则应触发 V4 阻断，请复核 vetoes.V4！")

    # 3. Pages
    pages_list = record.get("pages", [])
    if not isinstance(pages_list, list):
        raise ValueError("pages 须为数组。")
    pages_by_idx = {}
    for p in pages_list:
        p = _check_dict(p, "pages[]")
        ri = p.get("review_index")
        if type(ri) is not int or not 1 <= ri <= n or ri in pages_by_idx:
            raise ValueError(f"pages.review_index 无效或重复：{ri!r}")
        pages_by_idx[ri] = p

    observations: dict[str, list] = {code: [] for code in (page_ids + overall_ids)}

    def check_item(entry, code: str, loc: str):
        entry = _check_dict(entry, loc)
        val = entry.get("score")
        cdef = criteria[code]
        if val == NA:
            if not cdef["allows_na"] or (cdef["na_rule"] == "SINGLE_PAGE" and total_slides != 1):
                raise ValueError(f"{loc} 不允许标为「不适用」。")
        elif isinstance(val, (int, Decimal)) and not isinstance(val, bool) and val in (0, 1, 2):
            val = int(val)
        elif val is not None:
            raise ValueError(f"{loc}.score 须为 0 / 1 / 2 / 允许的不适用 / null。")
        ev_ok = _has_text(entry.get("evidence", ""), f"{loc}.evidence")
        if val is None or not ev_ok:
            pending.append(loc)
            return None
        observations[code].append(val)
        return val

    page_results = []
    for ri in range(1, n + 1):
        p = pages_by_idx.get(ri, {})
        slide_no = p.get("slide_no", ri)
        loc = f"p{slide_no}(#{ri})"
        role_ok = _has_text(p.get("role", ""), f"{loc}.role")
        if not role_ok:
            pending.append(f"{loc}.role")
        items_obj = _check_dict(p.get("items", {}), f"{loc}.items", set(page_ids))
        ratings = {code: check_item(items_obj.get(code, {}), code, f"{loc}.{code}") for code in page_ids}
        nums = [v for v in ratings.values() if type(v) is int]
        complete = role_ok and None not in ratings.values()
        pscore = float(rounded(Fraction(50 * sum(nums), len(nums)), 1)) if complete and nums else None
        page_results.append({
            "review_index": ri,
            "slide_no": slide_no,
            "role": p.get("role", "").strip(),
            "score": pscore,
            "complete": complete,
            "weak_items": {k: v for k, v in ratings.items() if v in (0, 1)},
        })

    # 4. Overall items
    overall_raw = _check_dict(record.get("overall", {}), "overall", set(overall_ids))
    overall_ratings = {code: check_item(overall_raw.get(code, {}), code, f"overall.{code}") for code in overall_ids}

    zero_pages = [p["slide_no"] for p in page_results if 0 in p["weak_items"].values()]
    zero_overall = [code for code, v in overall_ratings.items() if v == 0]
    zero_page_limit = 0 if n <= 5 else max(1, int(n * 0.10))

    # 5. Aggregate dual-axis & A-H dimensions
    item_scores = {}
    app_w = 0
    tot_pts = Fraction(0)
    aai_w = 0
    aai_pts = Fraction(0)
    dim_w: dict[str, int] = {d: 0 for d in "ABCDEFGH"}
    dim_pts: dict[str, Fraction] = {d: Fraction(0) for d in "ABCDEFGH"}

    for code in page_ids + overall_ids:
        cdef = criteria[code]
        vals = observations[code]
        nums = [v for v in vals if type(v) is int]
        needed = n if cdef["scope"] == "逐页" else 1
        complete = len(vals) == needed
        mean = None
        if complete:
            mean = Fraction(sum(nums), len(nums)) if nums else NA
            if nums:
                w = cdef["weight"]
                pts = Fraction(w, 2) * mean
                app_w += w
                tot_pts += pts
                dim_w[cdef["dim"]] += w
                dim_pts[cdef["dim"]] += pts
                if cdef["anti_ai"]:
                    aai_w += w
                    aai_pts += pts
        item_scores[code] = {
            "title": cdef["title"],
            "weight": cdef["weight"],
            "anti_ai": cdef["anti_ai"],
            "score": float(rounded(mean, 2)) if isinstance(mean, Fraction) else mean,
            "rated": len(vals),
            "applicable": len(nums),
            "required": needed,
        }

    all_complete = len(pending) == 0
    total_score = float(rounded(100 * tot_pts / app_w, 2)) if all_complete and app_w > 0 else None
    anti_ai_score = float(rounded(100 * aai_pts / aai_w, 2)) if all_complete and aai_w > 0 else None
    dim_scores = {
        d: (float(rounded(100 * dim_pts[d] / dim_w[d], 1)) if all_complete and dim_w[d] > 0 else None)
        for d in "ABCDEFGH"
    }

    # 6. Tier & Target verdict (identical to Excel v2.6 formulas!)
    if blocked_vetoes:
        tier = "D 级｜阻断交付"
        target_met = "阻断未达标"
    elif not all_complete or total_score is None or anti_ai_score is None:
        tier = "待完成检查"
        target_met = "待完成"
    elif total_score < 55 or anti_ai_score < 40:
        tier = "C 级｜明显 AI 味/重做"
        target_met = "未达目标"
    elif (
        total_score >= 88
        and anti_ai_score >= 85
        and len(zero_overall) == 0
        and len(zero_pages) <= zero_page_limit
        and len(s1_6_red) + len(s7_13_red) == 0
    ):
        tier = "S 级｜优秀手工标杆"
        req_aai = 85 if float(target) >= 88 else min(float(target), 72)
        target_met = "达到修订目标" if (total_score >= float(target) and anti_ai_score >= req_aai) else "未达目标"
    elif total_score >= 75 and anti_ai_score >= 72 and len(s1_6_red) == 0 and len(s7_13_red) <= 1:
        tier = "A 级｜良好手工级"
        req_aai = 85 if float(target) >= 88 else min(float(target), 72)
        target_met = (
            "达到修订目标"
            if (total_score >= float(target) and anti_ai_score >= req_aai and len(zero_overall) == 0 and len(s1_6_red) + len(s7_13_red) == 0)
            else "未达目标"
        )
    else:
        tier = "B 级｜混合·短板/AI味"
        target_met = "未达目标"

    # 7. Prioritized Fix Queue for revision loop
    fix_queue = []
    for bv in blocked_vetoes:
        fix_queue.append({"priority": "P0-否决阻断", "target": bv["id"], "detail": bv["evidence"]})
    for sr in s1_6_red + s7_13_red:
        fix_queue.append({"priority": "P1-红灯指纹", "target": f"{sr['id']} {sr['title']}", "detail": sr["evidence"]})
    for code in zero_overall:
        fix_queue.append({"priority": "P2-整稿0分", "target": f"{code} {criteria[code]['title']}", "detail": overall_raw[code].get("evidence", "").strip()})
    for p in page_results:
        z_items = [k for k, v in p["weak_items"].items() if v == 0]
        if z_items:
            fix_queue.append({"priority": "P3-单页0分", "target": f"p{p['slide_no']} ({', '.join(z_items)})", "detail": p["role"]})
    # High-impact Anti-AI & weighted weak items (< 1.5)
    weak_scored = []
    for code, info in item_scores.items():
        if isinstance(info["score"], (int, float)) and info["score"] < 1.5 and code not in zero_overall:
            weak_scored.append((0 if info["anti_ai"] else 1, -info["weight"] * (2.0 - info["score"]), code, info))
    weak_scored.sort()
    for _, _, code, info in weak_scored[:8]:
        tag = "P4-去AI味短板" if info["anti_ai"] else "P5-高权提分项"
        fix_queue.append({"priority": tag, "target": f"{code} {info['title']} (均分 {info['score']}/2, {info['weight']}权)", "detail": ""})

    return {
        "rubric_version": rubric["version"],
        "deck": record.get("deck", ""),
        "genre": rubric["genres"][genre_key]["label"],
        "mode": record.get("mode", "full"),
        "total_slides": total_slides,
        "reviewed_pages": sum(1 for p in page_results if p["complete"]),
        "page_count": n,
        "target": float(target),
        "tier": tier,
        "target_met": target_met,
        "total_score": total_score,
        "anti_ai_score": anti_ai_score,
        "applicable_weight": app_w,
        "anti_ai_weight": aai_w,
        "dim_scores": dim_scores,
        "blocked_vetoes": [v["id"] for v in blocked_vetoes],
        "s1_6_red": [s["id"] for s in s1_6_red],
        "s7_13_red": [s["id"] for s in s7_13_red],
        "s_mild": s_mild,
        "zero_overall": zero_overall,
        "zero_pages": zero_pages,
        "zero_page_limit": zero_page_limit,
        "warnings": warnings,
        "pending_count": len(pending),
        "pending": pending[:20],
        "fix_queue": fix_queue,
        "item_scores": item_scores,
        "page_results": page_results,
    }


def format_score_summary(res: dict) -> str:
    ai_red = res.get("s7_13_red", res.get("s7_12_red", res.get("s7_11_red", [])))
    lines = [
        f"=== PPT 质量评定报告（{res['rubric_version']}）：{res['deck']} ===",
        f"体裁：{res['genre']} | 模式：{res['mode']}（已核 {res['reviewed_pages']}/{res['page_count']} 页，全稿 {res['total_slides']} 页）",
        f"综合档位：{res['tier']} | 修订目标({res['target']})：{res['target_met']}",
        f"整体得分：{res['total_score']}（适用权 {res['applicable_weight']}）| 去 AI 味指数：{res['anti_ai_score']}（去AI权 {res['anti_ai_weight']}）",
        "八维分：" + " ".join(f"{k}={v}" for k, v in res["dim_scores"].items() if v is not None),
        f"否决阻断：{res['blocked_vetoes'] or '无'} | 工序红灯(S1-S6)：{res['s1_6_red'] or '无'} | AI味红灯(S7-S13)：{ai_red or '无'} | 整稿0分：{res['zero_overall'] or '无'} | 含0分页：{res['zero_pages'] or '无'} (上限{res['zero_page_limit']})",
    ]
    for w in res["warnings"]:
        lines.append(f"⚠ {w}")
    if res["pending_count"]:
        lines.append(f"待补核项（共 {res['pending_count']} 处，显示前 10）：{res['pending'][:10]}")
    if res["fix_queue"]:
        lines.append("优先修改队列：")
        for idx, fq in enumerate(res["fix_queue"][:10], 1):
            extra = f" — {fq['detail']}" if fq["detail"] else ""
            lines.append(f"  {idx}. [{fq['priority']}] {fq['target']}{extra}")
    return "\n".join(lines)


# =============================================================================
# SUBCOMMAND: diff
# =============================================================================
def diff_rounds(a: dict, b: dict) -> dict:
    def delta(x, y):
        if x is None or y is None:
            return None
        return round(y - x, 2)

    item_changes = []
    common = sorted(set(a["item_scores"]) & set(b["item_scores"]))
    for code in common:
        sa = a["item_scores"][code]["score"]
        sb = b["item_scores"][code]["score"]
        if isinstance(sa, (int, float)) and isinstance(sb, (int, float)) and abs(sb - sa) >= 0.05:
            item_changes.append({
                "id": code,
                "title": b["item_scores"][code]["title"],
                "before": sa,
                "after": sb,
                "delta": round(sb - sa, 2),
            })
    item_changes.sort(key=lambda x: -abs(x["delta"]))

    return {
        "before_deck": a["deck"],
        "after_deck": b["deck"],
        "tier": f"{a['tier']} -> {b['tier']}",
        "total_score": {"before": a["total_score"], "after": b["total_score"], "delta": delta(a["total_score"], b["total_score"])},
        "anti_ai_score": {"before": a["anti_ai_score"], "after": b["anti_ai_score"], "delta": delta(a["anti_ai_score"], b["anti_ai_score"])},
        "blocked_vetoes": {"before": a["blocked_vetoes"], "after": b["blocked_vetoes"]},
        "red_signals": {
            "before": a["s1_6_red"] + a.get("s7_13_red", a.get("s7_12_red", a.get("s7_11_red", []))),
            "after": b["s1_6_red"] + b.get("s7_13_red", b.get("s7_12_red", b.get("s7_11_red", []))),
        },
        "zero_overall": {"before": a["zero_overall"], "after": b["zero_overall"]},
        "zero_pages": {"before": a["zero_pages"], "after": b["zero_pages"]},
        "item_changes": item_changes,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rubric", type=Path, default=RUBRIC_JSON, help="v2.6 量表 JSON 路径")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_guide = sub.add_parser("guide", help="输出 v2.6 评分锚点、否决项与指纹规则")
    p_guide.add_argument("--genre", help="按体裁过滤 H 项：01 / 02 / 03 / 04 / other")
    p_guide.add_argument("--format", choices=("md", "json"), default="md")

    p_scan = sub.add_parser("scan", help="无依赖解析 .pptx XML 预检 S1–S13、中英字数密度、同题拆页率、满屏色块、花哨彩虹字色、目录页冗杂、卡片 ≤12pt 小字、局促页脚、嵌入大图清单、标题套娃、嵌入链接、生造黑话与复读")
    p_scan.add_argument("pptx", type=Path, help="待检 .pptx 文件路径")
    p_scan.add_argument("-o", "--output", type=Path, help="完整预检结果写入 JSON 文件")

    p_init = sub.add_parser("init", help="建立一轮 v2.6 空评审记录 JSON")
    p_init.add_argument("--deck", required=True, help="稿件名或版本号")
    p_init.add_argument("--genre", required=True, help="体裁：01 / 02 / 03 / 04 / other")
    p_init.add_argument("--pages", type=int, required=True, help="本次评审页数（全评或抽检页数）")
    p_init.add_argument("--total-slides", type=int, default=0, help="稿件总页数（默认等于 --pages）")
    p_init.add_argument("--mode", choices=("full", "sample"), default="full")
    p_init.add_argument("--slide-numbers", help="逗号分隔的原页号列表，如 1,2,5,10,15")
    p_init.add_argument("--target", type=Decimal, default=Decimal("88"))
    p_init.add_argument("-o", "--output", type=Path, help="输出 JSON 路径（默认打印）")

    p_score = sub.add_parser("score", help="校验并计算一轮评审记录的双轴得分与档位")
    p_score.add_argument("record", type=Path, help="评审记录 JSON 路径")
    p_score.add_argument("-o", "--output", type=Path, help="完整计分 JSON 输出路径")

    p_diff = sub.add_parser("diff", help="对比两轮评审记录的提分与修复变化")
    p_diff.add_argument("before", type=Path)
    p_diff.add_argument("after", type=Path)

    args = parser.parse_args()
    try:
        if args.cmd == "scan":
            res = scan_pptx(args.pptx)
            if args.output:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(format_scan_summary(res))
            if args.output:
                print(f"完整预检 JSON 已写入：{args.output}")
            return 0

        rubric = load_rubric(args.rubric)

        if args.cmd == "guide":
            print(cmd_guide(rubric, args.genre, args.format))
        elif args.cmd == "init":
            gk = normalize_genre(args.genre)
            s_nums = [int(x.strip()) for x in args.slide_numbers.split(",") if x.strip()] if args.slide_numbers else None
            rec = new_record(rubric, gk, args.pages, args.deck, args.mode, args.total_slides or args.pages, s_nums, args.target)
            txt = json.dumps(rec, ensure_ascii=False, indent=2) + "\n"
            if args.output:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(txt, encoding="utf-8")
                print(f"已创建 {rubric['version']} 评审模板：{args.output}（体裁 {rec['genre_label']}，{rec['page_count']} 页）")
            else:
                print(txt)
        elif args.cmd == "score":
            raw = json.loads(args.record.read_text(encoding="utf-8"), parse_float=Decimal)
            res = assess(raw, rubric)
            if args.output:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(format_score_summary(res))
            if args.output:
                print(f"完整计分 JSON 已写入：{args.output}")
        elif args.cmd == "diff":
            ra = assess(json.loads(args.before.read_text(encoding="utf-8"), parse_float=Decimal), rubric)
            rb = assess(json.loads(args.after.read_text(encoding="utf-8"), parse_float=Decimal), rubric)
            print(json.dumps(diff_rounds(ra, rb), ensure_ascii=False, indent=2))
    except (ArithmeticError, BadZipFile, ET.ParseError, FileNotFoundError, IndexError, KeyError, OSError, ValueError) as err:
        print(f"rubric.py error: {err}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
