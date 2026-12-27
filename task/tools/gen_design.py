# -*- coding: utf-8 -*-
"""苇浪坪音乐节海报设计稿生成脚本。

一次写出四份产物（内容全部自拟，不含真实海报、品牌标识、真实演出或票务数据）：
  02-inputs/设计稿-海报.svg      自绘分层设计稿，<g id> 分出七个图层
  02-inputs/海报标注.json        画板、七个图层的包围盒 / 字号 / 色值 / 层叠顺序、底板与描边、形状顶点、售罄样式
  02-inputs/ticket_tiers.csv     2 场次 × 3 票种，字段 session,tier,price_yuan,quota,sold
  03-reference/src/poster-data.js  页面运行数据（票种表由它渲染）

用法：
  python tools/gen_design.py                # 写到 task/（脚本所在目录的上一级）
  python tools/gen_design.py --out DIR      # 写到指定目录，便于比对产物是否逐字节一致

脚本不读时钟、不联网、不依赖随机数，重复运行产物逐字节相同。
票种 CSV 是本脚本的产物；页面数据里的票种数字由脚本解析刚写出的 CSV 文本得到，不是从磁盘读回，
所以改票种数字要改本脚本里的常量再重跑，不要手改 CSV。
"""
import argparse
import csv
import io
import json
import sys
from pathlib import Path


def _reconfigure_streams():
    """中文 Windows 控制台默认 GBK；统一改成 UTF-8、LF。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", newline="\n")
        except Exception:
            pass


# ---------------------------------------------------------------- 画板与图层
ARTBOARD = {"width": 1200, "height": 720}

# 合同给定的七个图层（按合同顺序列出）；z 为自下而上的层叠顺序。
# 排布：左上主标题 + 副标题，右上日期地点条，底部斜切块上左侧是票种表、右侧是主办方条。
LAYERS = [
    {"id": "bg", "name": "背景底色", "kind": "shape",
     "box": {"x": 0, "y": 0, "w": 1200, "h": 720}, "z": 1, "fill": "#F6EFE0"},
    {"id": "slant", "name": "斜切色块", "kind": "shape",
     "box": {"x": 0, "y": 290, "w": 1200, "h": 430}, "z": 2,
     "fill": "#4A2B5E", "fillAccent": "#C2255C"},
    {"id": "title", "name": "主标题", "kind": "text",
     "box": {"x": 64, "y": 28, "w": 620, "h": 204}, "z": 7,
     "fontSize": 76, "color": "#2A1B3D"},
    {"id": "subtitle", "name": "副标题", "kind": "text",
     "box": {"x": 64, "y": 240, "w": 500, "h": 46}, "z": 6,
     "fontSize": 28, "color": "#C2255C"},
    {"id": "datebar", "name": "日期地点条", "kind": "text",
     "box": {"x": 700, "y": 64, "w": 436, "h": 104}, "z": 5,
     "fontSize": 24, "color": "#F6EFE0",
     "plate": "#4A2B5E", "plateEdge": "#C2255C"},
    {"id": "tiers", "name": "三行票种表", "kind": "text",
     "box": {"x": 64, "y": 420, "w": 560, "h": 280}, "z": 3,
     "fontSize": 24, "color": "#2A1B3D",
     "plate": "#FFFDF8", "plateEdge": "#CFC5B3", "totalPlateEdge": "#C2255C"},
    {"id": "organizer", "name": "主办方条", "kind": "text",
     "box": {"x": 660, "y": 600, "w": 476, "h": 60}, "z": 4,
     "fontSize": 20, "color": "#F6EFE0",
     "plate": "#C2255C", "plateEdge": "#F6EFE0"},
]

# 层叠顺序（自下而上）：与上表 z 一致，与设计稿 <g> 的文档顺序一致。
STACKING_ORDER = ["bg", "slant", "tiers", "organizer", "datebar", "subtitle", "title"]

# 形状顶点（画板用户单位，1:1 CSS px）
SHAPES = {
    "bg": [
        {"tag": "rect", "role": "main", "x": 0, "y": 0, "width": 1200, "height": 720},
    ],
    "slant": [
        {"tag": "polygon", "role": "main",
         "points": "0,330 1200,470 1200,720 0,720"},
        {"tag": "polygon", "role": "accent",
         "points": "0,290 1200,430 1200,470 0,330"},
    ],
}

# 售罄样式（余票为 0 的行）
SOLD_OUT = {"color": "#6B655C", "plate": "#D9D3C7", "label": "售罄"}

# 底板描边口径：1 像素，全部落在底板框内
PLATE_EDGE = {
    "width": 1,
    "page": "CSS inset box-shadow（不占布局宽度）",
    "design": "SVG stroke-width=1，矩形向内收 0.5 使描边完全落在框内",
}

# 固定文案
COPY = {
    "subtitle": "夏末的芦苇、晚风与两夜现场",
    "organizer": "主办：苇浪坪音乐节组委会｜协办：苇浪坪管理处",
}

# 场次文案（音乐节名、主办方、场地均为虚构）
SESSIONS = [
    {"id": "fri", "label": "8月27日 周五",
     "titleName": "苇浪坪音乐节", "titleTag": "周五夜场",
     "dateLine": "2027.08.27（周五）18:30 开场", "venueLine": "苇浪坪 · 露天草坪"},
    {"id": "sat", "label": "8月28日 周六",
     "titleName": "苇浪坪音乐节", "titleTag": "周六夜场",
     "dateLine": "2027.08.28（周六）18:30 开场", "venueLine": "苇浪坪 · 露天草坪"},
]

# 票种数据：2 场次 × 3 票种（session, tier, price_yuan, quota, sold）
TIERS = [
    ("fri", "学生票", 199, 300, 300),
    ("fri", "标准票", 299, 400, 187),
    ("fri", "尊享票", 499, 120, 64),
    ("sat", "学生票", 219, 300, 241),
    ("sat", "标准票", 319, 400, 400),
    ("sat", "尊享票", 529, 120, 120),
]

# ---------------------------------------------------------------- 版式常量
# 与 assets/poster.css 一一对应；设计稿的文字位置按同一套数字算出。
TITLE_LINE_HEIGHT = 1.15
SUBTITLE_LINE_HEIGHT = 1.5
DATEBAR_LINE_HEIGHT = 1.4
DATEBAR_GAP = 6
DATEBAR_PAD_X = 24
TIER_ROW_H = 66
TIER_ROW_GAP = 10
TIER_PAD_X = 20
TIER_COL_PRICE = 80
TIER_COL_LEFT = 110
TIER_COL_FLAG = 70
TIER_COL_GAP = 10
TIER_TOTAL_MARGIN = 12
TIER_TOTAL_H = 50
ORGANIZER_LINE_HEIGHT = 1.4

FONT_STACK = ("Microsoft YaHei, PingFang SC, Hiragino Sans GB, Noto Sans CJK SC, "
              "Source Han Sans SC, WenQuanYi Micro Hei, sans-serif")

FLAG_TEXT_COLOR = "#F6EFE0"
FLAG_W = 60
FLAG_H = 32.8


def layer_by_id(layer_id):
    for layer in LAYERS:
        if layer["id"] == layer_id:
            return layer
    raise KeyError(layer_id)


def tiers_of(session_id):
    return [row for row in TIERS if row[0] == session_id]


def remaining(row):
    return row[3] - row[4]


def fmt_num(value):
    """SVG 坐标用紧凑数字：整数不带小数点。"""
    if isinstance(value, int):
        return str(value)
    text = ("%.2f" % value).rstrip("0").rstrip(".")
    return text if text else "0"


# ---------------------------------------------------------------- 设计稿 SVG
def svg_text(x, y, content, size, fill, weight, anchor="start"):
    return ('<text x="%s" y="%s" font-size="%s" fill="%s" font-weight="%s" '
            'text-anchor="%s" dominant-baseline="central">%s</text>'
            % (fmt_num(x), fmt_num(y), fmt_num(size), fill, weight, anchor, content))


def svg_plate(x, y, w, h, fill, edge, rx):
    """底板：矩形向内收 0.5、描边 1 像素，描边完全落在框内（与页面 inset box-shadow 等效）。"""
    return ('<rect class="plate" x="%s" y="%s" width="%s" height="%s" rx="%s" ry="%s" '
            'fill="%s" stroke="%s" stroke-width="1"/>'
            % (fmt_num(x + 0.5), fmt_num(y + 0.5), fmt_num(w - 1), fmt_num(h - 1),
               fmt_num(rx - 0.5), fmt_num(rx - 0.5), fill, edge))


def build_svg():
    session = SESSIONS[0]
    rows = tiers_of(session["id"])
    out = []
    out.append('<?xml version="1.0" encoding="UTF-8"?>')
    out.append('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 720" '
               'width="1200" height="720" font-family="%s">' % FONT_STACK)
    out.append('<title>苇浪坪音乐节海报设计稿（自绘分层稿，虚构）</title>')
    out.append('<desc>自绘分层设计稿：七个图层按层叠顺序自下而上排列，'
               '&lt;g id&gt; 与 海报标注.json 的图层 id 一一对应；'
               '画面为第一场次（%s）的状态。</desc>' % session["label"])

    for layer_id in STACKING_ORDER:
        layer = layer_by_id(layer_id)
        box = layer["box"]
        out.append('<g id="%s" data-layer="%s" data-z="%d">' % (layer["id"], layer["name"], layer["z"]))
        if layer["kind"] == "shape":
            for shape in SHAPES[layer_id]:
                if shape["tag"] == "rect":
                    out.append('<rect class="shape-%s" x="%s" y="%s" width="%s" height="%s" fill="%s"/>'
                               % (shape["role"], fmt_num(shape["x"]), fmt_num(shape["y"]),
                                  fmt_num(shape["width"]), fmt_num(shape["height"]), layer["fill"]))
                else:
                    fill = layer["fill"] if shape["role"] == "main" else layer["fillAccent"]
                    out.append('<polygon class="shape-%s" points="%s" fill="%s"/>'
                               % (shape["role"], shape["points"], fill))
        elif layer_id == "title":
            size = layer["fontSize"]
            line_h = size * TITLE_LINE_HEIGHT
            top = box["y"] + (box["h"] - 2 * line_h) / 2
            out.append(svg_text(box["x"], top + line_h / 2, session["titleName"],
                                size, layer["color"], 800))
            out.append(svg_text(box["x"], top + line_h * 1.5, session["titleTag"],
                                size, layer["color"], 800))
        elif layer_id == "subtitle":
            size = layer["fontSize"]
            out.append(svg_text(box["x"], box["y"] + box["h"] / 2, COPY["subtitle"],
                                size, layer["color"], 600))
        elif layer_id == "datebar":
            size = layer["fontSize"]
            line_h = size * DATEBAR_LINE_HEIGHT
            content = 2 * line_h + DATEBAR_GAP
            top = box["y"] + (box["h"] - content) / 2
            out.append(svg_plate(box["x"], box["y"], box["w"], box["h"],
                                 layer["plate"], layer["plateEdge"], 6))
            x = box["x"] + DATEBAR_PAD_X
            out.append(svg_text(x, top + line_h / 2, session["dateLine"], size, layer["color"], 600))
            out.append(svg_text(x, top + line_h * 1.5 + DATEBAR_GAP, session["venueLine"],
                                size, layer["color"], 400))
        elif layer_id == "tiers":
            size = layer["fontSize"]
            left = box["x"] + TIER_PAD_X
            name_w = (box["w"] - 2 * TIER_PAD_X - TIER_COL_PRICE - TIER_COL_LEFT
                      - TIER_COL_FLAG - 3 * TIER_COL_GAP)
            price_right = left + name_w + TIER_COL_GAP + TIER_COL_PRICE
            left_right = price_right + TIER_COL_GAP + TIER_COL_LEFT
            flag_center = left_right + TIER_COL_GAP + TIER_COL_FLAG / 2
            for index, row in enumerate(rows):
                row_y = box["y"] + index * (TIER_ROW_H + TIER_ROW_GAP)
                cy = row_y + TIER_ROW_H / 2
                sold_out = remaining(row) == 0
                plate = SOLD_OUT["plate"] if sold_out else layer["plate"]
                edge = "#B9B1A2" if sold_out else layer["plateEdge"]
                text_fill = SOLD_OUT["color"] if sold_out else layer["color"]
                out.append(svg_plate(box["x"], row_y, box["w"], TIER_ROW_H, plate, edge, 8))
                out.append(svg_text(left, cy, row[1], size, text_fill, 700))
                out.append(svg_text(price_right, cy, "¥%d" % row[2], size, text_fill, 600, "end"))
                out.append(svg_text(left_right, cy, "余票 %d" % remaining(row), size, text_fill, 600, "end"))
                if sold_out:
                    out.append('<rect class="flag" x="%s" y="%s" width="%s" height="%s" rx="%s" ry="%s" fill="%s"/>'
                               % (fmt_num(flag_center - FLAG_W / 2), fmt_num(cy - FLAG_H / 2),
                                  fmt_num(FLAG_W), fmt_num(FLAG_H), fmt_num(FLAG_H / 2),
                                  fmt_num(FLAG_H / 2), SOLD_OUT["color"]))
                    out.append(svg_text(flag_center, cy, SOLD_OUT["label"], size, FLAG_TEXT_COLOR, 700, "middle"))
            total_y = box["y"] + 3 * TIER_ROW_H + 2 * TIER_ROW_GAP + TIER_TOTAL_MARGIN
            total_cy = total_y + TIER_TOTAL_H / 2
            total_value = sum(remaining(row) for row in rows)
            out.append(svg_plate(box["x"], total_y, box["w"], TIER_TOTAL_H, layer["plate"],
                                 layer["totalPlateEdge"], 8))
            out.append(svg_text(left, total_cy, "合计余票", size, layer["color"], 600))
            out.append(svg_text(box["x"] + box["w"] - TIER_PAD_X, total_cy, str(total_value),
                                size, layer["color"], 800, "end"))
        elif layer_id == "organizer":
            size = layer["fontSize"]
            out.append(svg_plate(box["x"], box["y"], box["w"], box["h"], layer["plate"],
                                 layer["plateEdge"], 10))
            out.append(svg_text(box["x"] + box["w"] / 2, box["y"] + box["h"] / 2, COPY["organizer"],
                                size, layer["color"], 500, "middle"))
        out.append("</g>")

    out.append("</svg>")
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- 标注表
def build_annotation():
    layers = []
    for layer in LAYERS:
        entry = {
            "id": layer["id"],
            "name": layer["name"],
            "kind": layer["kind"],
            "box": dict(layer["box"]),
            "z": layer["z"],
        }
        if layer["kind"] == "shape":
            entry["fill"] = layer["fill"]
            if "fillAccent" in layer:
                entry["fillAccent"] = layer["fillAccent"]
            entry["shapes"] = [dict(shape) for shape in SHAPES[layer["id"]]]
        else:
            entry["fontSize"] = layer["fontSize"]
            entry["color"] = layer["color"]
            for key in ("plate", "plateEdge", "totalPlateEdge"):
                if key in layer:
                    entry[key] = layer[key]
        layers.append(entry)
    return {
        "artboard": {"width": ARTBOARD["width"], "height": ARTBOARD["height"],
                     "unit": "px", "scale": "1:1"},
        "layers": layers,
        "stackingOrder": list(STACKING_ORDER),
        "soldOut": dict(SOLD_OUT),
        "plateEdge": dict(PLATE_EDGE),
        "note": "画板用户单位 1:1 CSS px，不缩放；box 为图层包围盒（相对画板左上角）；"
                "z 为层叠顺序（1 在最下）；文字图层的 fontSize 与 color 为图层基准字号与文字色，"
                "plate 为底板色（票种表的 plate 即未售罄行的基准底板色），plateEdge 为底板描边色。",
    }


# ---------------------------------------------------------------- 票种 CSV
def build_csv():
    lines = ["session,tier,price_yuan,quota,sold"]
    for row in TIERS:
        lines.append("%s,%s,%d,%d,%d" % row)
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- 页面数据
def build_poster_data():
    # 票种数字从刚写出的 ticket_tiers.csv 文本解析而来，页面票种表与 CSV 同源。
    tiers = []
    for record in csv.DictReader(io.StringIO(build_csv())):
        tiers.append({
            "session": record["session"],
            "tier": record["tier"],
            "price_yuan": int(record["price_yuan"]),
            "quota": int(record["quota"]),
            "sold": int(record["sold"]),
        })
    return {
        "artboard": dict(ARTBOARD),
        "layers": [
            {
                "id": layer["id"],
                "name": layer["name"],
                "kind": layer["kind"],
                "box": dict(layer["box"]),
                "z": layer["z"],
            }
            for layer in LAYERS
        ],
        "stackingOrder": list(STACKING_ORDER),
        "soldOut": dict(SOLD_OUT),
        "copy": dict(COPY),
        "sessions": [dict(session) for session in SESSIONS],
        "tiers": tiers,
    }


def build_poster_data_js():
    payload = json.dumps(build_poster_data(), ensure_ascii=False, indent=2)
    return ("/* 苇浪坪音乐节海报运行数据 —— 由 tools/gen_design.py 生成，请勿手改。\n"
            "   票种数字与 02-inputs/ticket_tiers.csv 一致；余票与合计余票由页面按 quota - sold 现算。 */\n"
            "window.POSTER_DATA = %s;\n" % payload)


# ---------------------------------------------------------------- 写盘
def write_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def main():
    _reconfigure_streams()
    parser = argparse.ArgumentParser(description="生成苇浪坪音乐节海报设计稿、标注表、票种数据与页面数据")
    default_out = Path(__file__).resolve().parent.parent
    parser.add_argument("--out", default=str(default_out), help="输出根目录（默认 task/）")
    args = parser.parse_args()
    out = Path(args.out).resolve()

    targets = [
        (out / "02-inputs" / "设计稿-海报.svg", build_svg()),
        (out / "02-inputs" / "海报标注.json",
         json.dumps(build_annotation(), ensure_ascii=False, indent=2) + "\n"),
        (out / "02-inputs" / "ticket_tiers.csv", build_csv()),
        (out / "03-reference" / "src" / "poster-data.js", build_poster_data_js()),
    ]
    for path, text in targets:
        write_text(path, text)
        print("已写出 %s（%d 字节）" % (path.relative_to(out).as_posix(), len(text.encode("utf-8"))))


if __name__ == "__main__":
    main()
