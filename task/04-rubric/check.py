#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""苇浪坪音乐节海报设计稿复刻 · 自动判定脚本。

判定 rubric.md 的 10 条判据（视觉 3 / 功能 4 / 定量 3）与 17 条结构检查，
每条检查对应一条断言，逐条打印 pass/fail 与实测值；任一条失败即非零退出。

运行：
  python 04-rubric/check.py          # 在 task/ 下
  python 04-rubric/check.py          # 或任意目录（路径按脚本自身位置解析）

环境：Python 3 + Playwright（无头 Chromium）。脚本不读墙上时钟、不访问外部网络；
本地静态服务只监听 127.0.0.1 的空闲端口。
"""
import csv
import io
import json
import re
import sys
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from xml.etree import ElementTree

TASK_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = TASK_DIR.parent

VIEWPORTS = ((1200, 720), (1440, 900))
MODES = ("file", "http")

# 合同清单里的 13 个文件（相对 task/）与仓库根的 2 个文件
CONTRACT_FILES = (
    "01-brief/需求原文.md",
    "02-inputs/设计稿-海报.svg",
    "02-inputs/海报标注.json",
    "02-inputs/ticket_tiers.csv",
    "03-reference/index.html",
    "03-reference/src/poster-data.js",
    "03-reference/assets/poster.css",
    "03-reference/assets/poster.js",
    "03-reference/README.md",
    "04-rubric/rubric.md",
    "04-rubric/check.py",
    "05-licenses/来源与授权.md",
    "tools/gen_design.py",
)
ROOT_FILES = ("README.md", ".gitattributes")
PART_DIRS = ("01-brief", "02-inputs", "03-reference", "04-rubric")

# 合同给定的 R1–R8 主题
REQUIREMENT_TOPICS = {
    "R1": "画板与图层",
    "R2": "标注表",
    "R3": "票种数据",
    "R4": "场次联动",
    "R5": "售罄样式",
    "R6": "辅助线",
    "R7": "层叠顺序",
    "R8": "启动说明",
}

CSV_FIELDS = ("session", "tier", "price_yuan", "quota", "sold")

SCENE = "平面海报复刻"
TOPIC = "Visual Coding 参考设计复刻"
LEVEL = "困难"

BITMAP_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp")


def _reconfigure_streams():
    """中文 Windows 控制台默认 GBK；统一改成 UTF-8、LF。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", newline="\n")
        except Exception:
            pass


# ---------------------------------------------------------------- 页面快照
SNAPSHOT_JS = r"""
() => {
  const doc = document.documentElement;
  const artboard = document.getElementById('artboard');
  const toolbar = document.getElementById('toolbar');
  const r2 = (v) => Math.round(v * 100) / 100;
  const parseColor = (css) => {
    const m = /rgba?\(([^)]+)\)/.exec(css || '');
    if (!m) return { hex: null, alpha: null, raw: css || null };
    const parts = m[1].split(',').map((s) => parseFloat(s.trim()));
    if (parts.length < 3 || parts.some((n) => isNaN(n))) return { hex: null, alpha: null, raw: css || null };
    const h = (n) => ('0' + Math.round(n).toString(16)).slice(-2).toUpperCase();
    return { hex: '#' + h(parts[0]) + h(parts[1]) + h(parts[2]), alpha: parts.length >= 4 ? parts[3] : 1, raw: css };
  };
  const artRect = artboard.getBoundingClientRect();
  const rel = (el) => {
    const r = el.getBoundingClientRect();
    return { x: r2(r.left - artRect.left), y: r2(r.top - artRect.top), w: r2(r.width), h: r2(r.height) };
  };
  const pageRect = (el) => {
    const r = el.getBoundingClientRect();
    return { x: r2(r.left), y: r2(r.top), w: r2(r.width), h: r2(r.height) };
  };
  const rendered = (el) => {
    if (!el) return false;
    const cs = getComputedStyle(el);
    return cs.display !== 'none' && cs.visibility !== 'hidden' &&
      parseFloat(cs.opacity) > 0 && el.getClientRects().length > 0;
  };
  const inViewport = (el) => {
    const r = el.getBoundingClientRect();
    return r.left >= -0.5 && r.top >= -0.5 &&
      r.right <= window.innerWidth + 0.5 && r.bottom <= window.innerHeight + 0.5;
  };
  const hit = (el) => {
    const r = el.getBoundingClientRect();
    const cx = r.left + r.width / 2;
    const cy = r.top + r.height / 2;
    if (cx < 0 || cy < 0 || cx > window.innerWidth || cy > window.innerHeight) {
      return { cx: r2(cx), cy: r2(cy), hit: null, inside: false };
    }
    const target = document.elementFromPoint(cx, cy);
    return {
      cx: r2(cx), cy: r2(cy),
      hit: target ? (target.id || target.tagName) : null,
      inside: !!(target && (target === el || el.contains(target)))
    };
  };
  const textRects = (el) => {
    const out = [];
    const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    let node = walker.nextNode();
    while (node) {
      if (node.nodeValue && node.nodeValue.trim()) {
        const range = document.createRange();
        range.selectNodeContents(node);
        const rects = range.getClientRects();
        for (let i = 0; i < rects.length; i += 1) {
          const r = rects[i];
          if (r.width > 0 && r.height > 0) {
            out.push({ x: r2(r.left - artRect.left), y: r2(r.top - artRect.top), w: r2(r.width), h: r2(r.height) });
          }
        }
      }
      node = walker.nextNode();
    }
    return out;
  };
  const union = (rects) => {
    if (!rects.length) return null;
    let left = Infinity; let top = Infinity; let right = -Infinity; let bottom = -Infinity;
    rects.forEach((r) => {
      left = Math.min(left, r.x); top = Math.min(top, r.y);
      right = Math.max(right, r.x + r.w); bottom = Math.max(bottom, r.y + r.h);
    });
    return { x: r2(left), y: r2(top), w: r2(right - left), h: r2(bottom - top) };
  };
  const shapeUnion = (el) => {
    const rects = [];
    el.querySelectorAll('rect, polygon').forEach((shape) => {
      const r = shape.getBoundingClientRect();
      rects.push({ x: r2(r.left - artRect.left), y: r2(r.top - artRect.top), w: r2(r.width), h: r2(r.height) });
    });
    return union(rects);
  };
  const edgeSpread = (el) => {
    if (!el) return null;
    const shadow = getComputedStyle(el).boxShadow || '';
    const m = /(-?[\d.]+)px\s+(-?[\d.]+)px\s+(-?[\d.]+)px\s+(-?[\d.]+)px\s+inset/.exec(shadow);
    return { raw: shadow, spread: m ? parseFloat(m[4]) : null };
  };

  const layers = {};
  document.querySelectorAll('#artboard .layer').forEach((el) => {
    const id = el.id.replace(/^layer-/, '');
    const cs = getComputedStyle(el);
    const isShape = el.classList.contains('layer-shape');
    const entry = {
      id: id,
      rect: rel(el),
      zIndex: cs.zIndex,
      pointerEvents: cs.pointerEvents,
      display: cs.display,
      fontSize: parseFloat(cs.fontSize),
      color: parseColor(cs.color).hex,
      rendered: rendered(el),
      shapes: [],
      shapeRect: null,
      inkRect: null,
      fontSizes: []
    };
    if (isShape) {
      const main = el.querySelector('.shape-main');
      const accent = el.querySelector('.shape-accent');
      entry.fill = main ? parseColor(getComputedStyle(main).fill).hex : null;
      entry.fillAccent = accent ? parseColor(getComputedStyle(accent).fill).hex : null;
      el.querySelectorAll('rect, polygon').forEach((shape) => {
        entry.shapes.push({
          tag: shape.tagName.toLowerCase(),
          role: (shape.getAttribute('class') || '').indexOf('shape-accent') >= 0 ? 'accent' : 'main',
          points: shape.getAttribute('points'),
          x: shape.getAttribute('x'),
          y: shape.getAttribute('y'),
          width: shape.getAttribute('width'),
          height: shape.getAttribute('height')
        });
      });
      entry.shapeRect = shapeUnion(el);
    } else {
      entry.fill = null;
      entry.fillAccent = null;
      entry.inkRect = union(textRects(el));
      const sizes = [];
      el.querySelectorAll('*').forEach((child) => {
        sizes.push(parseFloat(getComputedStyle(child).fontSize));
      });
      entry.fontSizes = sizes;
    }
    layers[id] = entry;
  });

  const textOf = (sel) => {
    const node = document.querySelector(sel);
    return node ? node.textContent : null;
  };
  const linesOf = (sel) => Array.prototype.slice.call(document.querySelectorAll(sel))
    .map((node) => node.textContent);

  const rows = [];
  document.querySelectorAll('#layer-tiers .tier-row').forEach((row) => {
    const cs = getComputedStyle(row);
    const bg = parseColor(cs.backgroundColor);
    rows.push({
      name: (row.querySelector('.tier-name') || {}).textContent || '',
      price: (row.querySelector('.tier-price') || {}).textContent || '',
      left: (row.querySelector('.tier-left') || {}).textContent || '',
      flag: (row.querySelector('.tier-flag') || {}).textContent || '',
      soldOut: row.classList.contains('is-soldout'),
      color: parseColor(cs.color).hex,
      background: bg.hex,
      backgroundAlpha: bg.alpha,
      edgeSpread: edgeSpread(row).spread
    });
  });

  const guidesBox = document.getElementById('guides');
  const guides = [];
  if (guidesBox) {
    guidesBox.querySelectorAll('.guide').forEach((guide) => {
      const label = guide.querySelector('.guide-label');
      const isRendered = rendered(guide);
      guides.push({
        layer: guide.getAttribute('data-layer'),
        rect: isRendered ? rel(guide) : null,
        labelText: label ? label.textContent : null,
        labelRect: isRendered && label ? rel(label) : null,
        rendered: isRendered,
        labelRendered: rendered(label)
      });
    });
  }

  const buttons = [];
  document.querySelectorAll('#session-group .session-btn').forEach((button) => {
    const bg = parseColor(getComputedStyle(button).backgroundColor);
    buttons.push({
      session: button.getAttribute('data-session'),
      pressed: button.getAttribute('aria-pressed'),
      label: button.textContent,
      background: bg.hex,
      backgroundRaw: bg.raw,
      rect: pageRect(button),
      rendered: rendered(button),
      inViewport: inViewport(button)
    });
  });

  const toggle = document.getElementById('guide-toggle');
  const artCs = getComputedStyle(artboard);

  return {
    title: document.title,
    viewport: { w: window.innerWidth, h: window.innerHeight },
    scroll: {
      scrollWidth: doc.scrollWidth, clientWidth: doc.clientWidth,
      scrollHeight: doc.scrollHeight, clientHeight: doc.clientHeight
    },
    artboard: {
      rect: pageRect(artboard),
      relRect: rel(artboard),
      transform: artCs.transform,
      rendered: rendered(artboard),
      inViewport: inViewport(artboard),
      hit: hit(artboard),
      session: artboard.getAttribute('data-session'),
      guides: artboard.getAttribute('data-guides')
    },
    toolbar: {
      rect: pageRect(toolbar),
      rendered: rendered(toolbar),
      inViewport: inViewport(toolbar),
      hit: hit(toolbar)
    },
    layers: layers,
    layerCount: Object.keys(layers).length,
    rows: rows,
    titleLines: linesOf('#layer-title .title-line'),
    dateLines: linesOf('#layer-datebar .date-line, #layer-datebar .venue-line'),
    subtitleText: textOf('#layer-subtitle .subtitle-line'),
    organizerText: textOf('#layer-organizer .organizer-line'),
    totalLabel: textOf('#layer-tiers .tier-total-label'),
    totalText: textOf('#layer-tiers .tier-total-value'),
    plates: {
      datebar: edgeSpread(document.getElementById('layer-datebar')),
      total: edgeSpread(document.querySelector('#layer-tiers .tier-total')),
      organizer: edgeSpread(document.getElementById('layer-organizer'))
    },
    guides: guides,
    guidesVisible: guidesBox ? getComputedStyle(guidesBox).display !== 'none' : false,
    buttons: buttons,
    toggle: toggle ? {
      checked: toggle.getAttribute('aria-checked'),
      label: toggle.textContent.replace(/\s+/g, ' ').trim(),
      rect: pageRect(toggle),
      rendered: rendered(toggle),
      inViewport: inViewport(toggle)
    } : null,
    imgCount: document.querySelectorAll('img, image').length
  };
}
"""


NARROW_JS = r"""
() => {
  const doc = document.documentElement;
  const art = document.getElementById('artboard');
  window.scrollTo(0, 0);
  const r = art.getBoundingClientRect();
  const round = (v) => Math.round(v * 100) / 100;
  return {
    scrollWidth: doc.scrollWidth,
    clientWidth: doc.clientWidth,
    artLeft: round(r.left + window.scrollX),
    artRight: round(r.right + window.scrollX)
  };
}
"""


# ---------------------------------------------------------------- 场景
class Scenario:
    def __init__(self, mode, viewport):
        self.mode = mode
        self.viewport = viewport
        self.label = "%s × %d×%d" % ("file://" if mode == "file" else "本地服务", viewport[0], viewport[1])
        self.url = None
        self.error = None
        self.loaded = False
        self.snaps = {}
        self.console_errors = []
        self.page_errors = []
        self.failed_requests = []
        self.requests = []

    @property
    def ok(self):
        return self.error is None and bool(self.snaps)


class QuietHandler(SimpleHTTPRequestHandler):
    """不往 stderr 写访问日志。"""

    def log_message(self, fmt, *args):
        pass


def start_server(directory):
    handler = partial(QuietHandler, directory=str(directory))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def run_narrow(browser, ref_dir):
    """1100×700 视口下读一次画板在文档中的位置，用来验证窄视口下画板左缘可达。"""
    context = browser.new_context(viewport={"width": 1100, "height": 700})
    page = context.new_page()
    try:
        page.goto((ref_dir / "index.html").as_uri(), wait_until="load", timeout=20000)
        return page.evaluate(NARROW_JS)
    except Exception:
        return None
    finally:
        context.close()


def is_external(url, mode, port):
    if url.startswith("data:") or url.startswith("about:") or url.startswith("blob:"):
        return False
    if mode == "file":
        return not url.startswith("file://")
    return not url.startswith("http://127.0.0.1:%d/" % port)


def run_scenario(browser, mode, viewport, ref_dir, port):
    scenario = Scenario(mode, viewport)
    context = browser.new_context(viewport={"width": viewport[0], "height": viewport[1]})
    page = context.new_page()
    page.on("console", lambda msg: scenario.console_errors.append(msg.text) if msg.type == "error" else None)
    page.on("pageerror", lambda err: scenario.page_errors.append(str(err)))
    page.on("request", lambda req: scenario.requests.append(req.url))
    page.on("requestfailed", lambda req: scenario.failed_requests.append(req.url))
    try:
        if mode == "file":
            scenario.url = (ref_dir / "index.html").as_uri()
        else:
            scenario.url = "http://127.0.0.1:%d/index.html" % port
        page.goto(scenario.url, wait_until="load", timeout=20000)
        scenario.loaded = True
        scenario.snaps["initial"] = page.evaluate(SNAPSHOT_JS)
        page.locator("#guide-toggle").click(timeout=10000)
        scenario.snaps["guides_on"] = page.evaluate(SNAPSHOT_JS)
        page.locator("#guide-toggle").click(timeout=10000)
        scenario.snaps["guides_off"] = page.evaluate(SNAPSHOT_JS)
        page.locator(".session-btn").nth(1).click(timeout=10000)
        scenario.snaps["session2"] = page.evaluate(SNAPSHOT_JS)
        page.locator(".session-btn").nth(0).click(timeout=10000)
        scenario.snaps["session1_again"] = page.evaluate(SNAPSHOT_JS)
    except Exception as exc:
        scenario.error = "%s: %s" % (type(exc).__name__, exc)
    finally:
        context.close()
    return scenario


# ---------------------------------------------------------------- 解析工具
def read_bytes(path):
    try:
        return path.read_bytes()
    except Exception:
        return None


def read_text(path):
    raw = read_bytes(path)
    if raw is None:
        return None
    try:
        return raw.decode("utf-8")
    except Exception:
        return None


def find_section(text, heading):
    for index, line in enumerate(text.splitlines()):
        if line.strip() == heading:
            return index
    return -1


def parse_table(text, heading):
    """取 heading 之后的第一张 markdown 表，返回 (表头, 数据行)。"""
    start = find_section(text, heading)
    if start < 0:
        return None, None
    header = None
    rows = []
    for line in text.splitlines()[start + 1:]:
        stripped = line.strip()
        if stripped.startswith("|") and stripped.endswith("|"):
            cells = [cell.strip() for cell in stripped.strip("|").split("|")]
            if cells and all(cell and set(cell) <= set("-: ") for cell in cells):
                continue
            if header is None:
                header = cells
            else:
                rows.append(cells)
        elif header is not None:
            break
    return header, rows


def parse_rubric_criteria(text):
    criteria = []
    section = None
    current = None
    for line in text.splitlines():
        head = re.match(r"^##\s+(.+?)\s*$", line)
        if head:
            section = head.group(1)
            current = None
            continue
        item = re.match(r"^###\s+([VFQ]\d+)\s+·\s+(.+?)\s*$", line)
        if item:
            current = {"id": item.group(1), "name": item.group(2), "section": section or "", "fields": {}}
            criteria.append(current)
            continue
        if current is not None:
            field = re.match(r"^-\s*([^：:]+)[：:]\s*(.*)$", line)
            if field:
                current["fields"][field.group(1).strip()] = field.group(2).strip()
    return criteria


def parse_points(text):
    if not text:
        return ()
    return tuple(int(value) for value in re.findall(r"-?\d+", text))


def parse_svg(path):
    """返回 (groups, shapes)。groups 为文档顺序的 (id, data-layer, data-z)。"""
    text = read_text(path)
    if text is None:
        return None, None
    try:
        root = ElementTree.fromstring(text)
    except Exception:
        return None, None
    ns = "{http://www.w3.org/2000/svg}"
    groups = []
    shapes = {}
    for group in root.iter(ns + "g"):
        gid = group.get("id")
        if not gid:
            continue
        groups.append((gid, group.get("data-layer"), group.get("data-z")))
        entries = []
        for child in list(group):
            tag = child.tag.replace(ns, "")
            if tag not in ("rect", "polygon"):
                continue
            entries.append({
                "tag": tag,
                "role": "accent" if "shape-accent" in (child.get("class") or "") else "main",
                "class": child.get("class"),
                "points": child.get("points"),
                "x": child.get("x"),
                "y": child.get("y"),
                "width": child.get("width"),
                "height": child.get("height"),
                "strokeWidth": child.get("stroke-width"),
            })
        shapes[gid] = entries
    return groups, shapes


def parse_poster_data(text):
    if text is None:
        return None
    match = re.search(r"window\.POSTER_DATA\s*=\s*(\{.*\})\s*;", text, re.S)
    if not match:
        return None
    try:
        return json.loads(match.group(1))
    except Exception:
        return None


def parse_csv(text):
    if text is None:
        return None, None
    reader = csv.reader(io.StringIO(text))
    rows = [row for row in reader if row]
    if not rows:
        return None, None
    header = rows[0]
    records = []
    for row in rows[1:]:
        if len(row) != len(header):
            return header, None
        record = dict(zip(header, row))
        records.append(record)
    return header, records


def to_int(value):
    try:
        return int(str(value).strip())
    except Exception:
        return None


def box_tuple(box):
    return (float(box["x"]), float(box["y"]), float(box["w"]), float(box["h"]))


def rect_tuple(rect):
    return (float(rect["x"]), float(rect["y"]), float(rect["w"]), float(rect["h"]))


def max_deviation(left, right):
    return max(abs(a - b) for a, b in zip(left, right))


def first_difference(left, right, path=""):
    """两份快照逐字段比对，返回第一处不同的路径与取值；完全一致返回 None。"""
    if isinstance(left, dict) and isinstance(right, dict):
        for key in sorted(set(left) | set(right)):
            if key not in left or key not in right:
                return "%s/%s 只在一侧出现" % (path, key)
            found = first_difference(left[key], right[key], "%s/%s" % (path, key))
            if found:
                return found
        return None
    if isinstance(left, list) and isinstance(right, list):
        if len(left) != len(right):
            return "%s 长度 %d≠%d" % (path, len(left), len(right))
        for index, (item_left, item_right) in enumerate(zip(left, right)):
            found = first_difference(item_left, item_right, "%s[%d]" % (path, index))
            if found:
                return found
        return None
    if left != right:
        return "%s %r≠%r" % (path, left, right)
    return None


def content_state(snap):
    """快照里与视口滚动位置无关的内容状态，用于「切回后是否复原」的比对。"""
    return {
        "session": snap["artboard"]["session"],
        "guides": snap["artboard"]["guides"],
        "guidesVisible": snap["guidesVisible"],
        "layerCount": snap["layerCount"],
        "layers": snap["layers"],
        "rows": snap["rows"],
        "titleLines": snap["titleLines"],
        "dateLines": snap["dateLines"],
        "subtitleText": snap["subtitleText"],
        "organizerText": snap["organizerText"],
        "totalLabel": snap["totalLabel"],
        "totalText": snap["totalText"],
        "plates": snap["plates"],
        "guidesBoxes": snap["guides"],
        "buttons": [{key: button[key] for key in ("session", "pressed", "label", "background")}
                    for button in snap["buttons"]],
        "toggle": None if snap["toggle"] is None else {
            "checked": snap["toggle"]["checked"], "label": snap["toggle"]["label"]},
    }


def fmt(value):
    return "%.2f" % value


# ---------------------------------------------------------------- 上下文
class Context:
    def __init__(self, task_dir):
        self.task_dir = task_dir
        self.repo_dir = task_dir.parent
        self.ref_dir = task_dir / "03-reference"
        self.text = {}
        self.raw = {}
        self.annotation = None
        self.csv_header = None
        self.csv_rows = None
        self.data = None
        self.svg_groups = None
        self.svg_shapes = None
        self.brief = None
        self.rubric = None
        self.brief_requirements = None
        self.brief_layers = None
        self.brief_sessions = None
        self.brief_copy = None
        self.brief_tiers = None
        self.rubric_criteria = None
        self.rubric_structural = None
        self.scenarios = []
        self.narrow = None

    def load(self):
        for rel in CONTRACT_FILES:
            path = self.task_dir / rel
            self.raw[rel] = read_bytes(path)
            self.text[rel] = read_text(path)
        for rel in ROOT_FILES:
            self.raw["../" + rel] = read_bytes(self.repo_dir / rel)
            self.text["../" + rel] = read_text(self.repo_dir / rel)

        annotation_text = self.text.get("02-inputs/海报标注.json")
        if annotation_text is not None:
            try:
                self.annotation = json.loads(annotation_text)
            except Exception:
                self.annotation = None

        self.csv_header, self.csv_rows = parse_csv(self.text.get("02-inputs/ticket_tiers.csv"))
        self.data = parse_poster_data(self.text.get("03-reference/src/poster-data.js"))
        self.svg_groups, self.svg_shapes = parse_svg(self.task_dir / "02-inputs" / "设计稿-海报.svg")

        self.brief = self.text.get("01-brief/需求原文.md")
        self.rubric = self.text.get("04-rubric/rubric.md")

        if self.brief is not None:
            self.brief_requirements = re.findall(r"^###\s+(R\d+)\s+(.+?)\s*$", self.brief, re.M)
            _, self.brief_layers = parse_table(self.brief, "## 图层清单")
            _, self.brief_sessions = parse_table(self.brief, "## 场次文案表")
            _, self.brief_copy = parse_table(self.brief, "## 固定文案表")
            _, self.brief_tiers = parse_table(self.brief, "## 票种数据表")

        if self.rubric is not None:
            self.rubric_criteria = parse_rubric_criteria(self.rubric)
            _, rows = parse_table(self.rubric, "## 附：check.py 的结构检查（非判据）")
            self.rubric_structural = [row[0] for row in rows] if rows else None

    # ---- 便捷取值
    def csv_by_session(self):
        if not self.csv_rows:
            return None
        out = {}
        for record in self.csv_rows:
            session = record.get("session")
            price = to_int(record.get("price_yuan"))
            quota = to_int(record.get("quota"))
            sold = to_int(record.get("sold"))
            if None in (price, quota, sold):
                return None
            out.setdefault(session, []).append({
                "session": session,
                "tier": record.get("tier"),
                "price_yuan": price,
                "quota": quota,
                "sold": sold,
                "remaining": quota - sold,
            })
        return out

    def annotation_layers(self):
        if not isinstance(self.annotation, dict):
            return None
        layers = self.annotation.get("layers")
        if not isinstance(layers, list):
            return None
        return layers

    def layer_map(self):
        layers = self.annotation_layers()
        if layers is None:
            return None
        out = {}
        for layer in layers:
            if not isinstance(layer, dict) or "id" not in layer:
                return None
            out[layer["id"]] = layer
        return out

    def session_ids(self):
        if self.brief_sessions:
            return [row[0] for row in self.brief_sessions if row]
        if self.data and isinstance(self.data.get("sessions"), list):
            return [item.get("id") for item in self.data["sessions"]]
        return None


# ---------------------------------------------------------------- 结构检查
def check_s01(ctx):
    missing = []
    bad_encoding = []
    for rel in list(CONTRACT_FILES) + ["../" + name for name in ROOT_FILES]:
        raw = ctx.raw.get(rel)
        if not raw:
            missing.append(rel)
            continue
        if raw.startswith(b"\xef\xbb\xbf") or b"\r" in raw:
            bad_encoding.append(rel)
            continue
        try:
            raw.decode("utf-8")
        except Exception:
            bad_encoding.append(rel)
    dirs_missing = [name for name in PART_DIRS if not (ctx.task_dir / name).is_dir()]
    ok = not missing and not bad_encoding and not dirs_missing
    measured = "合同文件 %d/%d、根文件 %d/%d 均存在且非空；UTF-8 无 BOM、LF：%s；四部分目录：%s" % (
        len(CONTRACT_FILES) - len([m for m in missing if not m.startswith("../")]), len(CONTRACT_FILES),
        len(ROOT_FILES) - len([m for m in missing if m.startswith("../")]), len(ROOT_FILES),
        "全部合规" if not bad_encoding else "不合规 %s" % "、".join(bad_encoding),
        "齐全" if not dirs_missing else "缺 %s" % "、".join(dirs_missing),
    )
    if missing:
        measured += "；缺文件 %s" % "、".join(missing)
    return ok, measured


def check_s02(ctx):
    if ctx.brief is None or ctx.rubric_criteria is None:
        return False, "需求原文或 rubric.md 读不到"
    found = {}
    for req_id, name in ctx.brief_requirements or []:
        found[req_id] = name
    missing = [rid for rid in REQUIREMENT_TOPICS if rid not in found]
    wrong_name = [rid for rid, name in REQUIREMENT_TOPICS.items() if found.get(rid) != name]
    refs = {}
    for criterion in ctx.rubric_criteria:
        value = criterion["fields"].get("对应需求", "")
        refs[criterion["id"]] = [item for item in value.split("、") if item]
    covered = set()
    unknown = []
    for criterion_id, items in refs.items():
        for item in items:
            if item in REQUIREMENT_TOPICS:
                covered.add(item)
            else:
                unknown.append("%s→%s" % (criterion_id, item))
    uncovered = [rid for rid in REQUIREMENT_TOPICS if rid not in covered]
    ok = not missing and not wrong_name and not uncovered and not unknown and bool(refs)
    measured = "需求原文 R 条目 %d 个（缺 %s，主题不符 %s）；判据 %d 条引用 R %s；未被引用的 R：%s；未知引用：%s" % (
        len(found), "无" if not missing else "、".join(missing),
        "无" if not wrong_name else "、".join(wrong_name),
        len(refs), "、".join(sorted(covered)),
        "无" if not uncovered else "、".join(uncovered),
        "无" if not unknown else "、".join(unknown),
    )
    return ok, measured


def check_s03(ctx):
    if ctx.rubric_criteria is None or ctx.rubric_structural is None:
        return False, "rubric.md 读不到或没有结构检查附表"
    registry = {check_id for check_id, _group, _name, _func in CHECKS}
    groups = {"视觉": [], "功能": [], "定量": []}
    problems = []
    for criterion in ctx.rubric_criteria:
        fields = criterion["fields"]
        group = fields.get("分组", "")
        if group in groups:
            groups[group].append(criterion["id"])
        else:
            problems.append("%s 分组=%s" % (criterion["id"], group or "空"))
        for key in ("分组", "对应需求", "判定办法", "达标线（是/否）", "check.py 断言"):
            if not fields.get(key):
                problems.append("%s 缺 %s" % (criterion["id"], key))
        if fields.get("check.py 断言") != criterion["id"]:
            problems.append("%s 断言编号不符" % criterion["id"])
        if criterion["id"] not in registry:
            problems.append("%s 在 check.py 没有断言" % criterion["id"])
        section = criterion["section"]
        if not section.startswith(group):
            problems.append("%s 所在小节与分组不符" % criterion["id"])
    counts_ok = (len(groups["视觉"]) == 3 and len(groups["功能"]) == 4 and len(groups["定量"]) == 3)
    structural_missing = [sid for sid in ctx.rubric_structural if sid not in registry]
    structural_in_check = len([item for item in CHECKS if item[1] == "结构"])
    if len(ctx.rubric_structural) != structural_in_check:
        problems.append("附表 %d 条与 check.py 结构检查 %d 条不一致" % (
            len(ctx.rubric_structural), structural_in_check))
    ok = counts_ok and not problems and not structural_missing
    measured = "视觉 %d 条、功能 %d 条、定量 %d 条；字段与断言：%s；附表结构检查 %d 条、check.py 结构检查 %d 条（缺编号 %s）" % (
        len(groups["视觉"]), len(groups["功能"]), len(groups["定量"]),
        "齐全" if not problems else "；".join(problems),
        len(ctx.rubric_structural), structural_in_check,
        "无" if not structural_missing else "、".join(structural_missing),
    )
    return ok, measured


def check_s04(ctx):
    layers = ctx.layer_map()
    if layers is None or ctx.svg_groups is None:
        return False, "设计稿或标注表读不到"
    order = ctx.annotation.get("stackingOrder") if isinstance(ctx.annotation, dict) else None
    ids = [group[0] for group in ctx.svg_groups]
    names_ok = all(layers.get(gid, {}).get("name") == group[1] for gid, group in zip(ids, ctx.svg_groups))
    z_ok = all(str(layers.get(gid, {}).get("z")) == group[2] for gid, group in zip(ids, ctx.svg_groups))
    order_ok = order == ids
    count_ok = len(ids) == 7 and set(ids) == set(layers.keys())
    ok = count_ok and names_ok and z_ok and order_ok
    measured = "设计稿 <g> %d 个：%s；与标注表 id/图层名/z 一致：%s；文档顺序等于层叠顺序：%s" % (
        len(ids), "→".join(ids), "是" if names_ok and z_ok else "否", "是" if order_ok else "否")
    return ok, measured


def check_s05(ctx):
    layers = ctx.annotation_layers()
    if layers is None or ctx.annotation is None:
        return False, "海报标注.json 读不到"
    problems = []
    artboard = ctx.annotation.get("artboard", {})
    if artboard.get("width") != 1200 or artboard.get("height") != 720:
        problems.append("画板不是 1200×720")
    if len(layers) != 7:
        problems.append("图层数 %d" % len(layers))
    z_values = []
    for layer in layers:
        lid = layer.get("id")
        box = layer.get("box")
        if not isinstance(box, dict) or any(key not in box for key in ("x", "y", "w", "h")):
            problems.append("%s 缺包围盒" % lid)
            continue
        if any(to_int(box[key]) is None for key in ("x", "y", "w", "h")):
            problems.append("%s 包围盒不是整数" % lid)
        if to_int(layer.get("z")) is None:
            problems.append("%s 缺层叠顺序" % lid)
        else:
            z_values.append(to_int(layer.get("z")))
        if layer.get("kind") == "text":
            if to_int(layer.get("fontSize")) is None:
                problems.append("%s 缺字号" % lid)
            if not re.match(r"^#[0-9A-Fa-f]{6}$", str(layer.get("color", ""))):
                problems.append("%s 缺文字色值" % lid)
            if layer.get("plate") is not None:
                if not re.match(r"^#[0-9A-Fa-f]{6}$", str(layer.get("plate"))):
                    problems.append("%s 底板色格式不对" % lid)
                if not re.match(r"^#[0-9A-Fa-f]{6}$", str(layer.get("plateEdge", ""))):
                    problems.append("%s 缺底板描边色" % lid)
        elif layer.get("kind") == "shape":
            if not re.match(r"^#[0-9A-Fa-f]{6}$", str(layer.get("fill", ""))):
                problems.append("%s 缺填充色值" % lid)
            if not layer.get("shapes"):
                problems.append("%s 缺形状顶点" % lid)
        else:
            problems.append("%s 类型不明" % lid)
    tiers_layer = [layer for layer in layers if layer.get("id") == "tiers"]
    if not tiers_layer or not tiers_layer[0].get("plate"):
        problems.append("票种表缺基准底板色 plate")
    plate_edge = ctx.annotation.get("plateEdge", {})
    if to_int(plate_edge.get("width")) != 1:
        problems.append("plateEdge.width 不是 1")
    if not plate_edge.get("page") or not plate_edge.get("design"):
        problems.append("plateEdge 缺页面或设计稿口径")
    order = ctx.annotation.get("stackingOrder")
    if not isinstance(order, list) or len(order) != 7:
        problems.append("stackingOrder 不是 7 个")
    elif z_values and [layer["id"] for layer in sorted(layers, key=lambda item: to_int(item.get("z")) or 0)] != order:
        problems.append("stackingOrder 与 z 不一致")
    sold_out = ctx.annotation.get("soldOut", {})
    for key in ("color", "plate", "label"):
        if not sold_out.get(key):
            problems.append("soldOut 缺 %s" % key)
    brief_text = ctx.brief or ""
    for label, value in (("售罄文字色", sold_out.get("color")), ("售罄底板色", sold_out.get("plate")),
                         ("未售罄行底板色", tiers_layer[0].get("plate") if tiers_layer else None)):
        if value and str(value) not in brief_text:
            problems.append("需求原文没有写%s %s" % (label, value))

    brief_ok = True
    if ctx.brief_layers is None:
        brief_ok = False
        problems.append("需求原文没有图层清单表")
    else:
        by_id = {}
        for row in ctx.brief_layers:
            if len(row) >= 7:
                by_id[row[0]] = row
        for layer in layers:
            row = by_id.get(layer.get("id"))
            if row is None:
                brief_ok = False
                problems.append("需求原文图层清单缺 %s" % layer.get("id"))
                continue
            box = layer.get("box", {})
            expect_box = "%d,%d,%d,%d" % (to_int(box.get("x")) or 0, to_int(box.get("y")) or 0,
                                          to_int(box.get("w")) or 0, to_int(box.get("h")) or 0)
            if row[3] != expect_box:
                brief_ok = False
                problems.append("%s 包围盒与需求原文不一致" % layer.get("id"))
            if to_int(row[4]) != to_int(layer.get("z")):
                brief_ok = False
                problems.append("%s 层叠顺序与需求原文不一致" % layer.get("id"))
            if layer.get("kind") == "text":
                if to_int(row[5]) != to_int(layer.get("fontSize")):
                    brief_ok = False
                    problems.append("%s 字号与需求原文不一致" % layer.get("id"))
                if not row[6].startswith(str(layer.get("color"))):
                    brief_ok = False
                    problems.append("%s 色值与需求原文不一致" % layer.get("id"))
            else:
                if not row[6].startswith(str(layer.get("fill"))):
                    brief_ok = False
                    problems.append("%s 色值与需求原文不一致" % layer.get("id"))
    ok = not problems
    measured = "画板 1200×720、图层 %d 个、字段齐全：%s；与需求原文图层清单一致：%s" % (
        len(layers), "是" if not [p for p in problems if "需求原文" not in p] else "；".join(
            p for p in problems if "需求原文" not in p),
        "是" if brief_ok else "否")
    if problems:
        measured += "；问题：%s" % "；".join(problems)
    return ok, measured


def check_s06(ctx):
    if ctx.csv_header is None or ctx.csv_rows is None:
        return False, "ticket_tiers.csv 读不到或格式不对"
    problems = []
    if tuple(ctx.csv_header) != CSV_FIELDS:
        problems.append("字段名为 %s" % ",".join(ctx.csv_header))
    by_session = ctx.csv_by_session()
    if by_session is None:
        return False, "票种数字不是整数"
    if len(by_session) != 2:
        problems.append("场次数 %d" % len(by_session))
    for session, rows in by_session.items():
        if len(rows) != 3:
            problems.append("%s 票种数 %d" % (session, len(rows)))
        if not any(row["remaining"] == 0 for row in rows):
            problems.append("%s 没有余票为 0 的行" % session)
        for row in rows:
            if row["quota"] < row["sold"] or row["sold"] < 0 or row["price_yuan"] <= 0:
                problems.append("%s/%s 数字不合法" % (session, row["tier"]))
    tier_sets = [set(row["tier"] for row in rows) for rows in by_session.values()]
    if len(tier_sets) == 2 and tier_sets[0] != tier_sets[1]:
        problems.append("两个场次的票种名不一致")
    brief_ok = True
    if ctx.brief_tiers is None:
        brief_ok = False
        problems.append("需求原文没有票种数据表")
    else:
        if len(ctx.brief_tiers) != len(ctx.csv_rows):
            brief_ok = False
            problems.append("需求原文票种数据表行数与 CSV 不一致")
        else:
            for index, row in enumerate(ctx.brief_tiers):
                record = ctx.csv_rows[index]
                expect = [record.get("session"), record.get("tier"), record.get("price_yuan"),
                          record.get("quota"), record.get("sold")]
                if [cell.strip() for cell in row[:5]] != expect:
                    brief_ok = False
                    problems.append("需求原文第 %d 行与 CSV 不一致" % (index + 1))
    ok = not problems
    measured = "字段 %s；%d 场次 × %d 票种；每场次至少一行余票为 0：%s；与需求原文票种数据表一致：%s" % (
        ",".join(ctx.csv_header), len(by_session),
        max(len(rows) for rows in by_session.values()) if by_session else 0,
        "是" if not [p for p in problems if "余票为 0" in p] else "否",
        "是" if brief_ok else "否")
    if problems:
        measured += "；问题：%s" % "；".join(problems)
    return ok, measured


def check_s07(ctx):
    if ctx.data is None:
        return False, "src/poster-data.js 读不到或不是 window.POSTER_DATA"
    problems = []
    sessions = ctx.data.get("sessions")
    if not isinstance(sessions, list) or not sessions:
        return False, "poster-data.js 没有 sessions"
    if ctx.brief_sessions is None or ctx.brief_copy is None:
        return False, "需求原文没有场次文案表或固定文案表"
    if len(sessions) != len(ctx.brief_sessions):
        problems.append("场次数与需求原文不一致")
    else:
        keys = ("id", "label", "titleName", "titleTag", "dateLine", "venueLine")
        for index, session in enumerate(sessions):
            row = ctx.brief_sessions[index]
            for offset, key in enumerate(keys):
                if str(session.get(key)) != row[offset]:
                    problems.append("场次 %s 的 %s 与需求原文不一致" % (session.get("id"), key))
    copy_map = {row[0]: row[1] for row in ctx.brief_copy if len(row) >= 2}
    copy_data = ctx.data.get("copy", {})
    if copy_data.get("subtitle") != copy_map.get("副标题"):
        problems.append("副标题与需求原文不一致")
    if copy_data.get("organizer") != copy_map.get("主办方条"):
        problems.append("主办方条文案与需求原文不一致")
    tiers = ctx.data.get("tiers")
    if not isinstance(tiers, list) or ctx.csv_rows is None:
        problems.append("poster-data.js 没有票种数据")
    else:
        if len(tiers) != len(ctx.csv_rows):
            problems.append("票种行数与 CSV 不一致")
        else:
            for index, tier in enumerate(tiers):
                record = ctx.csv_rows[index]
                if (tier.get("session") != record.get("session") or tier.get("tier") != record.get("tier")
                        or to_int(tier.get("price_yuan")) != to_int(record.get("price_yuan"))
                        or to_int(tier.get("quota")) != to_int(record.get("quota"))
                        or to_int(tier.get("sold")) != to_int(record.get("sold"))):
                    problems.append("第 %d 行票种与 CSV 不一致" % (index + 1))
    layers = ctx.layer_map()
    data_layers = {item.get("id"): item for item in ctx.data.get("layers", [])} if isinstance(ctx.data.get("layers"), list) else {}
    if layers:
        for lid, layer in layers.items():
            item = data_layers.get(lid)
            if item is None or box_tuple(item.get("box", {})) != box_tuple(layer.get("box", {})):
                problems.append("%s 包围盒与标注表不一致" % lid)
    else:
        problems.append("标注表读不到，无法核对包围盒")
    ok = not problems
    measured = "场次文案 %d 场、固定文案 2 条、票种 %d 行、图层包围盒 %d 个与需求原文/CSV/标注表一致：%s" % (
        len(sessions), len(tiers) if isinstance(tiers, list) else 0, len(data_layers),
        "是" if not problems else "否")
    if problems:
        measured += "；问题：%s" % "；".join(problems)
    return ok, measured


def check_s08(ctx):
    text = ctx.text.get("05-licenses/来源与授权.md")
    if text is None:
        return False, "来源与授权.md 读不到"
    listed = []
    for folder in ("02-inputs", "03-reference"):
        base = ctx.task_dir / folder
        if not base.is_dir():
            return False, "%s 目录不存在" % folder
        for path in sorted(base.rglob("*")):
            if path.is_file():
                listed.append(path.relative_to(ctx.task_dir).as_posix())
    missing = [rel for rel in listed if rel not in text]
    keywords = ["AI 模型训练与评测", "允许改写加工", "不转售", "不再分发"]
    missing_keywords = [word for word in keywords if word not in text]
    ok = not missing and not missing_keywords and bool(listed)
    measured = "02-inputs/ 与 03-reference/ 共 %d 个文件，授权条目缺失：%s；授权口径缺失：%s" % (
        len(listed), "无" if not missing else "、".join(missing),
        "无" if not missing_keywords else "、".join(missing_keywords))
    return ok, measured


def check_s09(ctx):
    brief = ctx.brief
    html = ctx.text.get("03-reference/index.html")
    if brief is None or html is None:
        return False, "需求原文或 index.html 读不到"
    head = "\n".join(brief.splitlines()[:8])
    self_made = "自拟委托，不是真实委托脱敏" in head
    section_index = find_section(brief, "## 选题")
    section = "\n".join(brief.splitlines()[section_index:section_index + 8]) if section_index >= 0 else ""
    brief_ok = all(item in section for item in ("场景：%s" % SCENE, "题型：%s" % TOPIC, "难度：%s" % LEVEL))
    title_match = re.search(r"<title>(.*?)</title>", html, re.S)
    title = title_match.group(1).strip() if title_match else ""
    title_ok = all(item in title for item in (SCENE, TOPIC, LEVEL))
    ok = self_made and brief_ok and title_ok
    measured = "需求原文开头写明自拟委托：%s；选题段含场景/题型/难度：%s；页面 <title>「%s」含三处：%s" % (
        "是" if self_made else "否", "是" if brief_ok else "否", title, "是" if title_ok else "否")
    return ok, measured


def check_s10(ctx):
    problems = []
    html = ctx.text.get("03-reference/index.html")
    css = ctx.text.get("03-reference/assets/poster.css")
    js = ctx.text.get("03-reference/assets/poster.js")
    data_js = ctx.text.get("03-reference/src/poster-data.js")
    if html is None or css is None or js is None or data_js is None:
        return False, "页面文件读不到"
    if '<link rel="icon" href="data:,">' not in html:
        problems.append("头部缺 <link rel=\"icon\" href=\"data:,\">")
    scripts = re.findall(r"<script\b[^>]*>", html)
    if not scripts:
        problems.append("没有脚本标签")
    for tag in scripts:
        if "src=" not in tag:
            problems.append("有内联脚本 %s" % tag)
        if "type=\"module\"" in tag or "type='module'" in tag:
            problems.append("用了 ES module")
    for name, text in (("index.html", html), ("poster.css", css), ("poster.js", js), ("poster-data.js", data_js)):
        for url in re.findall(r"https?://[^\s\"'<>)]+", text):
            if url != "http://www.w3.org/2000/svg":
                problems.append("%s 含外链 %s" % (name, url))
        lowered = text.lower()
        for suffix in BITMAP_SUFFIXES:
            if suffix in lowered:
                problems.append("%s 含位图后缀 %s" % (name, suffix))
        if name.endswith(".css") and "url(" in text:
            problems.append("poster.css 含 url() 引用")
        if name.endswith(".css") and "@font-face" in text:
            problems.append("poster.css 含 @font-face")
    ok = not problems
    measured = "头部 icon、经典 <script src>、无外链、无位图引用：%s" % (
        "全部合规" if not problems else "；".join(problems))
    return ok, measured


def check_s11(ctx):
    ref_readme = ctx.text.get("03-reference/README.md")
    root_readme = ctx.text.get("../README.md")
    if ref_readme is None or root_readme is None:
        return False, "README 读不到"
    problems = []
    for word in ("index.html", "http.server", "gen_design.py"):
        if word not in ref_readme:
            problems.append("参考成品 README 缺 %s" % word)
    for word in ("是什么", "怎么跑", "怎么判", "check.py"):
        if word not in root_readme:
            problems.append("根 README 缺 %s" % word)
    ok = not problems
    measured = "参考成品 README 的启动与构建说明、根 README 的三段说明：%s" % (
        "齐全" if not problems else "；".join(problems))
    return ok, measured


def check_s12(ctx):
    css = ctx.text.get("03-reference/assets/poster.css")
    if css is None:
        return False, "poster.css 读不到"
    problems = []
    if "@media" in css:
        problems.append("样式表含 @media")
    for scenario in ctx.scenarios:
        snap = scenario.snaps.get("initial")
        if snap is None:
            problems.append("%s 未取得快照" % scenario.label)
            continue
        board = snap["artboard"]["relRect"]
        if abs(board["w"] - 1200) > 0.5 or abs(board["h"] - 720) > 0.5:
            problems.append("%s 画板 %.2f×%.2f" % (scenario.label, board["w"], board["h"]))
        if snap["artboard"]["transform"] not in ("none", "matrix(1, 0, 0, 1, 0, 0)"):
            problems.append("%s 画板 transform=%s" % (scenario.label, snap["artboard"]["transform"]))
        for layer_id, layer in sorted(snap["layers"].items()):
            if layer["pointerEvents"] != "none":
                problems.append("%s 图层 %s pointer-events=%s" % (scenario.label, layer_id, layer["pointerEvents"]))
    ok = not problems
    measured = "画板 1200×720、transform 为 none、7 个图层 pointer-events: none、样式表无 @media：%s" % (
        "四种组合全部满足" if not problems else "；".join(problems))
    return ok, measured


def check_s13(ctx):
    problems = []
    total_console = 0
    total_page = 0
    total_failed = 0
    for scenario in ctx.scenarios:
        total_console += len(scenario.console_errors)
        total_page += len(scenario.page_errors)
        total_failed += len(scenario.failed_requests)
        if not scenario.loaded:
            problems.append("%s 页面未加载" % scenario.label)
        if scenario.console_errors or scenario.page_errors or scenario.failed_requests:
            problems.append("%s 有报错" % scenario.label)
    ok = not problems
    measured = "四种组合 console error %d、pageerror %d、请求失败 %d" % (total_console, total_page, total_failed)
    if problems:
        measured += "；问题：%s" % "、".join(problems)
    return ok, measured


def check_s14(ctx):
    problems = []
    external = []
    local_count = 0
    for scenario in ctx.scenarios:
        port = scenario_port(scenario)
        for url in scenario.requests:
            if is_external(url, scenario.mode, port):
                external.append("%s → %s" % (scenario.label, url))
            else:
                local_count += 1
        if not scenario.loaded:
            problems.append("%s 页面未加载" % scenario.label)
    ok = not external and not problems
    measured = "四种组合外部请求 %d 个；本地请求 %d 个（含 data:）" % (len(external), local_count)
    if external:
        measured += "；外部：%s" % "、".join(external[:4])
    if problems:
        measured += "；问题：%s" % "、".join(problems)
    return ok, measured


def scenario_port(scenario):
    match = re.search(r":(\d+)/", scenario.url or "")
    return int(match.group(1)) if match else 0


def check_s15(ctx):
    problems = []
    details = []
    for scenario in ctx.scenarios:
        snap = scenario.snaps.get("initial")
        if snap is None:
            problems.append("%s 未取得快照" % scenario.label)
            continue
        scroll = snap["scroll"]
        details.append("%s %d/%d×%d/%d" % (scenario.label, scroll["scrollWidth"], scroll["clientWidth"],
                                           scroll["scrollHeight"], scroll["clientHeight"]))
        if scroll["scrollWidth"] > scroll["clientWidth"]:
            problems.append("%s 横向溢出" % scenario.label)
        if scenario.viewport == (1200, 720) and scroll["scrollHeight"] <= scroll["clientHeight"]:
            problems.append("%s 页面没有高于视口（工具条应在画板上方）" % scenario.label)
    ok = not problems
    measured = "scrollWidth/clientWidth × scrollHeight/clientHeight：%s；横向溢出：%s" % (
        "、".join(details), "无" if not problems else "；".join(problems))
    return ok, measured


def check_s16(ctx):
    problems = []
    counts = []
    for scenario in ctx.scenarios:
        snap = scenario.snaps.get("initial")
        if snap is None:
            problems.append("%s 未取得快照" % scenario.label)
            continue
        counts.append(snap["imgCount"])
        if snap["imgCount"] != 0:
            problems.append("%s 有 %d 个 img/image" % (scenario.label, snap["imgCount"]))
    ok = not problems
    measured = "四种组合 img 与 SVG image 元素数：%s" % (
        "、".join(str(count) for count in counts) if counts else "无快照")
    if problems:
        measured += "；问题：%s" % "、".join(problems)
    return ok, measured


def check_s17(ctx):
    layers = ctx.layer_map()
    if layers is None or ctx.svg_shapes is None:
        return False, "标注表或设计稿读不到"
    problems = []
    compared = 0
    for scenario in ctx.scenarios:
        snap = scenario.snaps.get("initial")
        if snap is None:
            problems.append("%s 未取得快照" % scenario.label)
            continue
        for lid, layer in sorted(layers.items()):
            if layer.get("kind") != "shape":
                continue
            expect = layer.get("shapes") or []
            page_shapes = snap["layers"].get(lid, {}).get("shapes") or []
            svg_shapes = ctx.svg_shapes.get(lid) or []
            for label, shapes in (("页面", page_shapes), ("设计稿", svg_shapes)):
                if len(shapes) != len(expect):
                    problems.append("%s %s %s 形状数 %d≠%d" % (scenario.label, lid, label, len(shapes), len(expect)))
                    continue
                for index, shape in enumerate(shapes):
                    want = expect[index]
                    if shape.get("tag") != want.get("tag") or shape.get("role") != want.get("role"):
                        problems.append("%s %s %s 第 %d 个形状类型不符" % (scenario.label, lid, label, index + 1))
                        continue
                    if want.get("tag") == "polygon":
                        if parse_points(shape.get("points")) != parse_points(want.get("points")):
                            problems.append("%s %s %s 第 %d 个多边形顶点不符" % (scenario.label, lid, label, index + 1))
                    else:
                        for key in ("x", "y", "width", "height"):
                            if to_int(shape.get(key)) != to_int(want.get(key)):
                                problems.append("%s %s %s 第 %d 个矩形 %s 不符" % (scenario.label, lid, label, index + 1, key))
                    compared += 1
            page_layer = snap["layers"].get(lid, {})
            if page_layer.get("fill") != layer.get("fill"):
                problems.append("%s %s 主填充色不符" % (scenario.label, lid))
            if layer.get("fillAccent") and page_layer.get("fillAccent") != layer.get("fillAccent"):
                problems.append("%s %s 副填充色不符" % (scenario.label, lid))
    ok = not problems
    measured = "背景矩形与斜切多边形在页面、设计稿、标注表三方比对 %d 项：%s" % (
        compared, "全部一致" if not problems else "；".join(problems[:6]))
    return ok, measured


def check_s18(ctx):
    """底板描边口径：页面 inset box-shadow 与设计稿 SVG stroke 都是 1 像素。"""
    if ctx.annotation is None:
        return False, "标注表读不到"
    problems = []
    expect = to_int(ctx.annotation.get("plateEdge", {}).get("width"))
    if expect != 1:
        problems.append("标注表 plateEdge.width 不是 1")
    design_widths = []
    if ctx.svg_shapes is None:
        problems.append("设计稿读不到")
    else:
        for _gid, shapes in sorted(ctx.svg_shapes.items()):
            for shape in shapes:
                if shape.get("class") == "plate":
                    design_widths.append(to_int(shape.get("strokeWidth")))
        if not design_widths:
            problems.append("设计稿没有底板矩形")
        for width in design_widths:
            if width != 1:
                problems.append("设计稿底板描边 %s 像素" % width)
    page_widths = []
    for scenario in ctx.scenarios:
        snap = scenario.snaps.get("initial")
        if snap is None:
            problems.append("%s 未取得快照" % scenario.label)
            continue
        plates = snap.get("plates") or {}
        for name, node in (("日期地点条", plates.get("datebar")), ("合计行", plates.get("total")),
                           ("主办方条", plates.get("organizer"))):
            spread = None if node is None else node.get("spread")
            if spread is None:
                problems.append("%s %s 没有 inset 描边" % (scenario.label, name))
            elif abs(spread - 1.0) > 0.01:
                problems.append("%s %s 描边 %.2f 像素" % (scenario.label, name, spread))
            else:
                page_widths.append(spread)
        for row in snap["rows"]:
            spread = row.get("edgeSpread")
            if spread is None or abs(spread - 1.0) > 0.01:
                problems.append("%s 票种行「%s」描边 %s" % (scenario.label, row["name"], spread))
            else:
                page_widths.append(spread)
    ok = not problems
    measured = "标注表描边口径 %s 像素；设计稿底板描边 %s；页面底板描边实测 %s（四种组合）" % (
        expect, "、".join(str(width) for width in design_widths) or "无",
        "全部 1 像素" if page_widths and not problems else "、".join(sorted(set(str(width) for width in page_widths))) or "无")
    if problems:
        measured += "；问题：%s" % "；".join(problems[:6])
    return ok, measured


def check_s19(ctx):
    """窄于 1200 像素的视口下，画板左缘可达。"""
    data = ctx.narrow
    if not data:
        return False, "未取得 1100 宽视口读数"
    problems = []
    if data["scrollWidth"] < 1200:
        problems.append("scrollWidth %d < 1200" % data["scrollWidth"])
    if data["artLeft"] < -0.5:
        problems.append("画板左偏移 %.2f 为负" % data["artLeft"])
    if data["artRight"] > data["scrollWidth"] + 0.5:
        problems.append("画板右缘 %.2f 超出 scrollWidth %d" % (data["artRight"], data["scrollWidth"]))
    ok = not problems
    measured = "1100×700 视口：scrollWidth %d、clientWidth %d；画板在文档中的左偏移 %.2f、右缘 %.2f：%s" % (
        data["scrollWidth"], data["clientWidth"], data["artLeft"], data["artRight"],
        "画板左缘可达" if not problems else "；".join(problems))
    return ok, measured


# ---------------------------------------------------------------- 判据
def _each(ctx, snap_name):
    return [(scenario, scenario.snaps.get(snap_name)) for scenario in ctx.scenarios]


def check_v1(ctx):
    """合同点名的视觉例：1440×900 下工具条与画板同屏可见，且文字图层完全落在画板内。

    另外断言：每个文字图层的文字墨迹框都落在它自己的图层框内（容差 0.5 像素），
    否则文字会压到别的图层上而画板本身看不出问题。
    """
    layers = ctx.layer_map()
    if layers is None:
        return False, "标注表读不到"
    text_layers = [lid for lid, layer in sorted(layers.items()) if layer.get("kind") == "text"]
    problems = []
    same_screen = []
    worst_board = 0.0
    worst_box = 0.0
    for scenario, snap in _each(ctx, "initial"):
        if snap is None:
            problems.append("%s 未取得快照" % scenario.label)
            continue
        if scenario.viewport == (1440, 900):
            for name in ("toolbar", "artboard"):
                node = snap[name]
                if not node["inViewport"]:
                    problems.append("%s %s 不在视口内" % (scenario.label, name))
                if not node["rendered"]:
                    problems.append("%s %s 未渲染" % (scenario.label, name))
                if not node["hit"]["inside"]:
                    problems.append("%s %s 中心点命中失败" % (scenario.label, name))
            same_screen.append("%s：工具条 %.0f,%.0f,%.0f×%.0f 命中 %s；画板 %.0f,%.0f,%.0f×%.0f 命中 %s" % (
                scenario.label,
                snap["toolbar"]["rect"]["x"], snap["toolbar"]["rect"]["y"],
                snap["toolbar"]["rect"]["w"], snap["toolbar"]["rect"]["h"], snap["toolbar"]["hit"]["hit"],
                snap["artboard"]["rect"]["x"], snap["artboard"]["rect"]["y"],
                snap["artboard"]["rect"]["w"], snap["artboard"]["rect"]["h"], snap["artboard"]["hit"]["hit"]))
        for lid in text_layers:
            layer = snap["layers"].get(lid)
            if layer is None:
                problems.append("%s 缺图层 %s" % (scenario.label, lid))
                continue
            box = layer["rect"]
            overflow = max(-box["x"], -box["y"], box["x"] + box["w"] - 1200.0, box["y"] + box["h"] - 720.0)
            worst_board = max(worst_board, overflow)
            if overflow > 0.5:
                problems.append("%s %s 图层框越出画板 %.2f" % (scenario.label, lid, overflow))
            ink = layer.get("inkRect")
            if not ink:
                problems.append("%s %s 没有文字" % (scenario.label, lid))
                continue
            board_over = max(-ink["x"], -ink["y"], ink["x"] + ink["w"] - 1200.0, ink["y"] + ink["h"] - 720.0)
            worst_board = max(worst_board, board_over)
            if board_over > 0.5:
                problems.append("%s %s 文字墨迹越出画板 %.2f" % (scenario.label, lid, board_over))
            box_over = max(box["x"] - ink["x"], box["y"] - ink["y"],
                           ink["x"] + ink["w"] - (box["x"] + box["w"]),
                           ink["y"] + ink["h"] - (box["y"] + box["h"]))
            worst_box = max(worst_box, box_over)
            if box_over > 0.5:
                problems.append("%s %s 文字溢出所属图层框 %.2f" % (scenario.label, lid, box_over))
    ok = not problems and bool(same_screen) and bool(text_layers)
    measured = ("1440×900 视口下工具条与画板同屏（视口内、已渲染、中心点命中）：%s；"
                "五个文字图层对画板最大越界 %.2f 像素、对所属图层框最大越界 %.2f 像素（容差 0.5）") % (
        "；".join(same_screen) if not problems else "；".join(problems[:6]), worst_board, worst_box)
    return ok, measured


def check_v3(ctx):
    """工具条控件可见可读；当前场次按钮高亮，初始与切到第二场次后都要成立。"""
    session_ids = ctx.session_ids()
    if not session_ids or len(session_ids) < 2:
        return False, "场次标识读不到"
    problems = []
    details = []
    for scenario in ctx.scenarios:
        if scenario.viewport != (1440, 900):
            continue
        for snap_name, session_id in (("initial", session_ids[0]), ("session2", session_ids[1])):
            snap = scenario.snaps.get(snap_name)
            if snap is None:
                problems.append("%s %s 未取得快照" % (scenario.label, snap_name))
                continue
            buttons = snap["buttons"]
            toggle = snap["toggle"]
            if len(buttons) != 2:
                problems.append("%s %s 场次按钮 %d 个" % (scenario.label, snap_name, len(buttons)))
            if toggle is None:
                problems.append("%s %s 没有辅助线开关" % (scenario.label, snap_name))
            controls = [("场次按钮 %s" % button["session"], button) for button in buttons]
            if toggle is not None:
                controls.append(("辅助线开关", toggle))
            for name, node in controls:
                if not node["inViewport"]:
                    problems.append("%s %s %s 不在视口内" % (scenario.label, snap_name, name))
                if not node["rendered"]:
                    problems.append("%s %s %s 未渲染" % (scenario.label, snap_name, name))
                if not (node.get("label") or "").strip():
                    problems.append("%s %s %s 没有文字" % (scenario.label, snap_name, name))
            pressed = [button for button in buttons if button["pressed"] == "true"]
            others = [button for button in buttons if button["pressed"] != "true"]
            if len(pressed) != 1 or not others:
                problems.append("%s %s 选中按钮 %d 个" % (scenario.label, snap_name, len(pressed)))
            else:
                if pressed[0]["session"] != session_id:
                    problems.append("%s %s 选中的是 %s，应为 %s" % (scenario.label, snap_name,
                                                                 pressed[0]["session"], session_id))
                if pressed[0]["background"] == others[0]["background"]:
                    problems.append("%s %s 当前场次按钮未高亮（背景色 %s）" % (scenario.label, snap_name,
                                                                      pressed[0]["background"]))
            if scenario.mode == "file":
                details.append("%s %s：%s" % (
                    snap_name, session_id,
                    "、".join("%s「%s」%s%s" % (button["session"], button["label"], button["backgroundRaw"],
                                              "（选中）" if button["pressed"] == "true" else "")
                              for button in buttons)))
    ok = not problems and bool(details)
    measured = "工具条控件可见可读、当前场次按钮高亮（初始与切换后都成立）：%s" % (
        "；".join(details) if not problems else "；".join(problems[:6]))
    return ok, measured


def _row_expectations(ctx, session_id):
    by_session = ctx.csv_by_session()
    if not by_session or session_id not in by_session:
        return None
    return by_session[session_id]


def check_v2(ctx):
    """售罄行置灰并标「售罄」，未售罄行样式不变（文字色与底板色都按标注表比对）。"""
    layers = ctx.layer_map()
    if layers is None or ctx.annotation is None:
        return False, "标注表读不到"
    sold_out = ctx.annotation.get("soldOut", {})
    tiers_layer = layers.get("tiers", {})
    base_color = tiers_layer.get("color")
    base_plate = tiers_layer.get("plate")
    session_ids = ctx.session_ids()
    if not session_ids or len(session_ids) < 2:
        return False, "场次标识读不到"
    problems = []
    if not base_plate:
        problems.append("标注表缺票种表基准底板色 plate")
    summary = []
    for scenario in ctx.scenarios:
        for snap_name, session_id in (("initial", session_ids[0]), ("session2", session_ids[1])):
            snap = scenario.snaps.get(snap_name)
            if snap is None:
                problems.append("%s %s 未取得快照" % (scenario.label, snap_name))
                continue
            rows = _row_expectations(ctx, session_id)
            if rows is None:
                problems.append("CSV 里没有场次 %s" % session_id)
                continue
            expect_by_tier = {row["tier"]: row for row in rows}
            sold_count = 0
            normal_count = 0
            for row in snap["rows"]:
                expect = expect_by_tier.get(row["name"])
                if expect is None:
                    problems.append("%s %s 出现未知票种 %s" % (scenario.label, session_id, row["name"]))
                    continue
                should_sell_out = expect["remaining"] == 0
                if should_sell_out:
                    sold_count += 1
                    if not row["soldOut"]:
                        problems.append("%s %s %s 未置灰" % (scenario.label, session_id, row["name"]))
                    if row["color"] != sold_out.get("color"):
                        problems.append("%s %s %s 文字色 %s≠%s" % (scenario.label, session_id, row["name"],
                                                                  row["color"], sold_out.get("color")))
                    if row["background"] != sold_out.get("plate"):
                        problems.append("%s %s %s 底板色 %s≠%s" % (scenario.label, session_id, row["name"],
                                                                  row["background"], sold_out.get("plate")))
                    if row["flag"] != sold_out.get("label"):
                        problems.append("%s %s %s 标记 %s" % (scenario.label, session_id, row["name"], row["flag"]))
                else:
                    normal_count += 1
                    if row["soldOut"]:
                        problems.append("%s %s %s 被误置灰" % (scenario.label, session_id, row["name"]))
                    if row["color"] != base_color:
                        problems.append("%s %s %s 文字色 %s≠%s" % (scenario.label, session_id, row["name"],
                                                                  row["color"], base_color))
                    if row["background"] != base_plate:
                        problems.append("%s %s %s 底板色 %s≠%s" % (scenario.label, session_id, row["name"],
                                                                  row["background"], base_plate))
                    if row["flag"]:
                        problems.append("%s %s %s 未售罄却带标记 %s" % (scenario.label, session_id, row["name"], row["flag"]))
            if scenario.mode == "file" and scenario.viewport == (1200, 720):
                summary.append("%s 售罄 %d 行、未售罄 %d 行" % (session_id, sold_count, normal_count))
    ok = not problems and bool(summary)
    measured = ("售罄行置灰（文字 %s、底板 %s）并标「%s」；未售罄行文字 %s、底板 %s：%s") % (
        sold_out.get("color"), sold_out.get("plate"), sold_out.get("label"),
        base_color, base_plate,
        "；".join(summary) if not problems else "；".join(problems[:6]))
    return ok, measured


def check_f1(ctx):
    session_ids = ctx.session_ids()
    if not session_ids or len(session_ids) < 2 or ctx.brief_sessions is None:
        return False, "场次文案表读不到"
    second_id = session_ids[1]
    brief_row = None
    for row in ctx.brief_sessions:
        if row and row[0] == second_id:
            brief_row = row
    rows = _row_expectations(ctx, second_id)
    if brief_row is None or rows is None:
        return False, "第二场次的文案或票种数据读不到"
    expect_date = [brief_row[4], brief_row[5]]
    problems = []
    details = []
    for scenario, snap in _each(ctx, "session2"):
        if snap is None:
            problems.append("%s 未取得快照" % scenario.label)
            continue
        if snap["artboard"]["session"] != second_id:
            problems.append("%s 当前场次为 %s" % (scenario.label, snap["artboard"]["session"]))
        if list(snap["dateLines"]) != expect_date:
            problems.append("%s 日期地点条 %s" % (scenario.label, "/".join(snap["dateLines"])))
        if len(snap["rows"]) != 3:
            problems.append("%s 票种表 %d 行" % (scenario.label, len(snap["rows"])))
        else:
            for index, row in enumerate(snap["rows"]):
                expect = rows[index]
                if row["name"] != expect["tier"]:
                    problems.append("%s 第 %d 行票种名 %s" % (scenario.label, index + 1, row["name"]))
                if row["price"] != "¥%d" % expect["price_yuan"]:
                    problems.append("%s 第 %d 行票价 %s" % (scenario.label, index + 1, row["price"]))
                if row["left"] != "余票 %d" % expect["remaining"]:
                    problems.append("%s 第 %d 行余票 %s" % (scenario.label, index + 1, row["left"]))
        if scenario.mode == "file" and scenario.viewport == (1200, 720):
            details.append("切到 %s：日期地点条「%s / %s」；三行 %s" % (
                second_id, snap["dateLines"][0] if snap["dateLines"] else "",
                snap["dateLines"][1] if len(snap["dateLines"]) > 1 else "",
                " / ".join("%s%s%s" % (row["name"], row["price"], row["left"]) for row in snap["rows"])))
    ok = not problems and bool(details)
    measured = "切场次后日期地点条与票种表三行同时换成该场次数据：%s" % (
        "；".join(details) if not problems else "；".join(problems[:6]))
    return ok, measured


def check_f2(ctx):
    session_ids = ctx.session_ids()
    if not session_ids or len(session_ids) < 2 or ctx.brief_sessions is None or ctx.brief_copy is None:
        return False, "场次文案表或固定文案表读不到"
    second_id = session_ids[1]
    brief_row = None
    for row in ctx.brief_sessions:
        if row and row[0] == second_id:
            brief_row = row
    rows = _row_expectations(ctx, second_id)
    copy_map = {row[0]: row[1] for row in ctx.brief_copy if len(row) >= 2}
    if brief_row is None or rows is None:
        return False, "第二场次的文案或票种数据读不到"
    expect_title = [brief_row[2], brief_row[3]]
    expect_total = str(sum(row["remaining"] for row in rows))
    problems = []
    details = []
    for scenario in ctx.scenarios:
        snap2 = scenario.snaps.get("session2")
        snap1 = scenario.snaps.get("initial")
        if snap2 is None or snap1 is None:
            problems.append("%s 未取得快照" % scenario.label)
            continue
        if list(snap2["titleLines"]) != expect_title:
            problems.append("%s 主标题 %s" % (scenario.label, "/".join(snap2["titleLines"])))
        if snap2["totalText"] != expect_total:
            problems.append("%s 合计余票 %s≠%s" % (scenario.label, snap2["totalText"], expect_total))
        if snap2["subtitleText"] != copy_map.get("副标题") or snap2["subtitleText"] != snap1["subtitleText"]:
            problems.append("%s 副标题变了" % scenario.label)
        if snap2["organizerText"] != copy_map.get("主办方条") or snap2["organizerText"] != snap1["organizerText"]:
            problems.append("%s 主办方条变了" % scenario.label)
        again = scenario.snaps.get("session1_again")
        if again is None:
            problems.append("%s 未取得切回第一场次的快照" % scenario.label)
        else:
            difference = first_difference(content_state(snap1), content_state(again))
            if difference:
                problems.append("%s 切回后与初始不一致：%s" % (scenario.label, difference))
        if scenario.mode == "file" and scenario.viewport == (1200, 720):
            details.append("切到 %s：主标题「%s / %s」、合计余票 %s；副标题与主办方条不变；切回后与初始读数一致" % (
                second_id, snap2["titleLines"][0] if snap2["titleLines"] else "",
                snap2["titleLines"][1] if len(snap2["titleLines"]) > 1 else "", snap2["totalText"]))
    ok = not problems and bool(details)
    measured = "切场次后主标题与合计余票同步换、副标题与主办方条不变，切回后与初始一致：%s" % (
        "；".join(details) if not problems else "；".join(problems[:6]))
    return ok, measured


def check_f3(ctx):
    layers = ctx.layer_map()
    if layers is None:
        return False, "标注表读不到"
    problems = []
    details = []
    for scenario in ctx.scenarios:
        on = scenario.snaps.get("guides_on")
        off = scenario.snaps.get("guides_off")
        if on is None or off is None:
            problems.append("%s 未取得快照" % scenario.label)
            continue
        if on["artboard"]["guides"] != "on" or not on["guidesVisible"]:
            problems.append("%s 辅助线未打开" % scenario.label)
        if on["toggle"] is None or on["toggle"]["checked"] != "true":
            problems.append("%s 开关状态未置为开" % scenario.label)
        if len(on["guides"]) != 7:
            problems.append("%s 包围盒 %d 个" % (scenario.label, len(on["guides"])))
        worst = 0.0
        seen = set()
        for guide in on["guides"]:
            lid = guide["layer"]
            seen.add(lid)
            layer = layers.get(lid)
            if layer is None:
                problems.append("%s 辅助线图层 %s 不在标注表里" % (scenario.label, lid))
                continue
            if not guide["rendered"] or not guide["labelRendered"]:
                problems.append("%s 辅助线 %s 未渲染" % (scenario.label, lid))
            if guide["labelText"] != layer.get("name"):
                problems.append("%s 辅助线 %s 图层名 %s" % (scenario.label, lid, guide["labelText"]))
            if guide["rect"] is None:
                continue
            deviation = max_deviation(rect_tuple(guide["rect"]), box_tuple(layer["box"]))
            worst = max(worst, deviation)
            if deviation > 1.0:
                problems.append("%s 辅助线 %s 位置偏差 %.2f" % (scenario.label, lid, deviation))
            label_rect = guide.get("labelRect")
            if label_rect is None or label_rect["x"] < -0.5 or label_rect["y"] < -0.5 \
                    or label_rect["x"] + label_rect["w"] > 1200.5 or label_rect["y"] + label_rect["h"] > 720.5:
                problems.append("%s 辅助线 %s 图层名未渲染或越出画板" % (scenario.label, lid))
        if seen != set(layers.keys()):
            problems.append("%s 辅助线图层不全" % scenario.label)
        if off["artboard"]["guides"] != "off" or off["guidesVisible"]:
            problems.append("%s 关闭后辅助线仍在" % scenario.label)
        if any(guide["rendered"] for guide in off["guides"]):
            problems.append("%s 关闭后仍有可见包围盒" % scenario.label)
        if off["toggle"] is None or off["toggle"]["checked"] != "false":
            problems.append("%s 开关状态未置为关" % scenario.label)
        if scenario.mode == "file" and scenario.viewport == (1200, 720):
            details.append("开：%d 个包围盒 + %d 个图层名，位置最大偏差 %.2f 像素；关：可见 %d 个" % (
                len(on["guides"]), len([g for g in on["guides"] if g["labelText"]]), worst,
                len([g for g in off["guides"] if g["rendered"]])))
    ok = not problems and bool(details)
    measured = "辅助线开关：%s" % ("；".join(details) if not problems else "；".join(problems[:6]))
    return ok, measured


def check_f4(ctx):
    session_ids = ctx.session_ids()
    if not session_ids:
        return False, "场次标识读不到"
    problems = []
    details = []
    for scenario, snap in _each(ctx, "initial"):
        if snap is None:
            problems.append("%s 未取得快照" % scenario.label)
            continue
        board = snap["artboard"]["relRect"]
        if abs(board["w"] - 1200) > 0.5 or abs(board["h"] - 720) > 0.5:
            problems.append("%s 画板 %.2f×%.2f" % (scenario.label, board["w"], board["h"]))
        if snap["layerCount"] != 7:
            problems.append("%s 图层 %d 个" % (scenario.label, snap["layerCount"]))
        if len(snap["rows"]) != 3:
            problems.append("%s 票种表 %d 行" % (scenario.label, len(snap["rows"])))
        if not snap["buttons"] or snap["buttons"][0]["session"] != session_ids[0] \
                or snap["buttons"][0]["pressed"] != "true":
            problems.append("%s 初始场次按钮状态不对" % scenario.label)
        if snap["artboard"]["guides"] != "off" or snap["toggle"] is None or snap["toggle"]["checked"] != "false":
            problems.append("%s 初始辅助线未关闭" % scenario.label)
        details.append("%s：画板 %.0f×%.0f、图层 %d、票种表 %d 行、初始 %s" % (
            scenario.label, board["w"], board["h"], snap["layerCount"], len(snap["rows"]), session_ids[0]))
    ok = not problems and len(details) == 4
    measured = "两种启动方式 × 两种视口：%s" % ("；".join(details) if not problems else "；".join(problems[:6]))
    return ok, measured


def check_q1(ctx):
    layers = ctx.layer_map()
    if layers is None:
        return False, "标注表读不到"
    session_ids = ctx.session_ids()
    if not session_ids or len(session_ids) < 2:
        return False, "场次标识读不到"
    problems = []
    worst = 0.0
    totals = []
    for scenario in ctx.scenarios:
        for snap_name, session_id in (("initial", session_ids[0]), ("session2", session_ids[1])):
            snap = scenario.snaps.get(snap_name)
            if snap is None:
                problems.append("%s %s 未取得快照" % (scenario.label, snap_name))
                continue
            for lid, layer in sorted(layers.items()):
                page_layer = snap["layers"].get(lid)
                if page_layer is None:
                    problems.append("%s 缺图层 %s" % (scenario.label, lid))
                    continue
                deviation = max_deviation(rect_tuple(page_layer["rect"]), box_tuple(layer["box"]))
                worst = max(worst, deviation)
                if deviation > 1.0:
                    problems.append("%s %s 包围盒偏差 %.2f" % (scenario.label, lid, deviation))
                if layer.get("kind") == "shape" and page_layer.get("shapeRect"):
                    shape_dev = max_deviation(rect_tuple(page_layer["shapeRect"]), box_tuple(layer["box"]))
                    worst = max(worst, shape_dev)
                    if shape_dev > 1.0:
                        problems.append("%s %s 形状包围盒偏差 %.2f" % (scenario.label, lid, shape_dev))
            rows = _row_expectations(ctx, session_id)
            if rows is None:
                problems.append("CSV 里没有场次 %s" % session_id)
                continue
            expect_total = sum(row["remaining"] for row in rows)
            if snap["totalText"] != str(expect_total):
                problems.append("%s %s 合计余票 %s≠%d" % (scenario.label, session_id, snap["totalText"], expect_total))
            if scenario.mode == "file" and scenario.viewport == (1200, 720) and snap_name == "initial":
                totals.append("%s 场合计余票 %s（CSV 现算 %d）" % (session_ids[0], snap["totalText"], expect_total))
            if scenario.mode == "file" and scenario.viewport == (1200, 720) and snap_name == "session2":
                totals.append("%s 场合计余票 %s（CSV 现算 %d）" % (session_ids[1], snap["totalText"], expect_total))
    ok = not problems and bool(totals)
    measured = "七个图层包围盒与标注表最大偏差 %.2f 像素（阈值 1）；%s" % (
        worst, "、".join(totals) if not problems else "；".join(problems[:6]))
    return ok, measured


def check_q2(ctx):
    session_ids = ctx.session_ids()
    if not session_ids or len(session_ids) < 2:
        return False, "场次标识读不到"
    problems = []
    details = []
    for scenario in ctx.scenarios:
        for snap_name, session_id in (("initial", session_ids[0]), ("session2", session_ids[1])):
            snap = scenario.snaps.get(snap_name)
            if snap is None:
                problems.append("%s %s 未取得快照" % (scenario.label, snap_name))
                continue
            rows = _row_expectations(ctx, session_id)
            if rows is None:
                problems.append("CSV 里没有场次 %s" % session_id)
                continue
            if len(snap["rows"]) != len(rows):
                problems.append("%s %s 票种表 %d 行" % (scenario.label, session_id, len(snap["rows"])))
                continue
            sold_out_rows = 0
            for index, row in enumerate(snap["rows"]):
                expect = rows[index]
                if row["name"] != expect["tier"]:
                    problems.append("%s %s 第 %d 行票种名 %s≠%s" % (scenario.label, session_id, index + 1,
                                                                row["name"], expect["tier"]))
                if row["price"] != "¥%d" % expect["price_yuan"]:
                    problems.append("%s %s 第 %d 行票价 %s≠¥%d" % (scenario.label, session_id, index + 1,
                                                                row["price"], expect["price_yuan"]))
                if row["left"] != "余票 %d" % expect["remaining"]:
                    problems.append("%s %s 第 %d 行余票 %s≠余票 %d" % (scenario.label, session_id, index + 1,
                                                                    row["left"], expect["remaining"]))
                if row["soldOut"]:
                    sold_out_rows += 1
            expect_sold_out = len([row for row in rows if row["remaining"] == 0])
            if sold_out_rows != expect_sold_out:
                problems.append("%s %s 售罄行 %d≠%d" % (scenario.label, session_id, sold_out_rows, expect_sold_out))
            if scenario.mode == "file" and scenario.viewport == (1200, 720):
                details.append("%s：%s；售罄 %d 行" % (
                    session_id,
                    "、".join("%s %s %s" % (row["name"], row["price"], row["left"]) for row in snap["rows"]),
                    sold_out_rows))
    ok = not problems and bool(details)
    measured = "每行余票 = quota − sold、票种名与票价与 CSV 一致：%s" % (
        "；".join(details) if not problems else "；".join(problems[:6]))
    return ok, measured


def check_q3(ctx):
    layers = ctx.layer_map()
    if layers is None or ctx.annotation is None:
        return False, "标注表读不到"
    order = ctx.annotation.get("stackingOrder")
    if not isinstance(order, list):
        return False, "标注表缺 stackingOrder"
    problems = []
    details = []
    for scenario, snap in _each(ctx, "initial"):
        if snap is None:
            problems.append("%s 未取得快照" % scenario.label)
            continue
        pairs = []
        for lid, layer in snap["layers"].items():
            try:
                pairs.append((int(layer["zIndex"]), lid))
            except Exception:
                problems.append("%s %s z-index=%s" % (scenario.label, lid, layer["zIndex"]))
        pairs.sort()
        actual_order = [lid for _z, lid in pairs]
        if actual_order != order:
            problems.append("%s 层叠顺序 %s≠%s" % (scenario.label, "→".join(actual_order), "→".join(order)))
        sizes = []
        for lid, layer in sorted(layers.items()):
            page_layer = snap["layers"].get(lid)
            if page_layer is None:
                problems.append("%s 缺图层 %s" % (scenario.label, lid))
                continue
            if layer.get("kind") == "text":
                expect_size = float(layer.get("fontSize"))
                sizes.append("%s %d" % (lid, round(page_layer["fontSize"])))
                if abs(page_layer["fontSize"] - expect_size) > 0.5:
                    problems.append("%s %s 字号 %.2f≠%.2f" % (scenario.label, lid, page_layer["fontSize"], expect_size))
                for size in page_layer["fontSizes"]:
                    if abs(size - expect_size) > 0.5:
                        problems.append("%s %s 内部字号 %.2f≠%.2f" % (scenario.label, lid, size, expect_size))
                        break
                if page_layer["color"] != layer.get("color"):
                    problems.append("%s %s 文字色 %s≠%s" % (scenario.label, lid, page_layer["color"], layer.get("color")))
            else:
                if page_layer.get("fill") != layer.get("fill"):
                    problems.append("%s %s 填充色 %s≠%s" % (scenario.label, lid, page_layer.get("fill"), layer.get("fill")))
                if layer.get("fillAccent") and page_layer.get("fillAccent") != layer.get("fillAccent"):
                    problems.append("%s %s 副填充色 %s≠%s" % (scenario.label, lid, page_layer.get("fillAccent"),
                                                           layer.get("fillAccent")))
        if scenario.mode == "file" and scenario.viewport == (1200, 720):
            details.append("层叠顺序 %s；字号 %s" % ("→".join(actual_order), "、".join(sizes)))
    ok = not problems and bool(details)
    measured = "层叠顺序、字号、色值与标注表一致：%s" % (
        "；".join(details) if not problems else "；".join(problems[:6]))
    return ok, measured


# ---------------------------------------------------------------- 登记表
CHECKS = (
    ("S01", "结构", "合同文件清单齐全", check_s01),
    ("S02", "结构", "R1–R8 与 rubric 双向覆盖", check_s02),
    ("S03", "结构", "rubric 分组与断言齐全", check_s03),
    ("S04", "结构", "设计稿分层", check_s04),
    ("S05", "结构", "标注表结构", check_s05),
    ("S06", "结构", "票种 CSV", check_s06),
    ("S07", "结构", "页面数据与来源一致", check_s07),
    ("S08", "结构", "来源与授权", check_s08),
    ("S09", "结构", "选题与自拟声明", check_s09),
    ("S10", "结构", "零构建零外链（静态）", check_s10),
    ("S11", "结构", "启动与构建说明", check_s11),
    ("S12", "结构", "画板口径（运行时）", check_s12),
    ("S13", "结构", "无 console error", check_s13),
    ("S14", "结构", "无外部请求", check_s14),
    ("S15", "结构", "无横向滚动条", check_s15),
    ("S16", "结构", "页面内无 img", check_s16),
    ("S17", "结构", "形状三方一致", check_s17),
    ("S18", "结构", "底板描边口径", check_s18),
    ("S19", "结构", "窄视口下画板左缘可达", check_s19),
    ("V1", "视觉", "工具条与画板同屏可见，文字图层完全落在画板内", check_v1),
    ("V2", "视觉", "售罄行置灰并标「售罄」，未售罄行样式不变", check_v2),
    ("V3", "视觉", "工具条控件可见可读，当前场次按钮高亮", check_v3),
    ("F1", "功能", "切场次后日期地点条与票种表三行同时换", check_f1),
    ("F2", "功能", "切场次后主标题与合计余票同步换", check_f2),
    ("F3", "功能", "辅助线开关叠出七个包围盒与图层名", check_f3),
    ("F4", "功能", "两种启动方式都能渲染出完整画板", check_f4),
    ("Q1", "定量", "包围盒偏差不超过 1 像素且合计余票等于 CSV 现算值", check_q1),
    ("Q2", "定量", "每行余票等于 quota − sold", check_q2),
    ("Q3", "定量", "层叠顺序、字号、色值与标注表一致", check_q3),
)


def run_scenarios(ctx):
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:
        for mode in MODES:
            for viewport in VIEWPORTS:
                scenario = Scenario(mode, viewport)
                scenario.error = "Playwright 不可用：%s" % exc
                ctx.scenarios.append(scenario)
        return

    server = start_server(ctx.ref_dir)
    port = server.server_address[1]
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            try:
                for mode in MODES:
                    for viewport in VIEWPORTS:
                        ctx.scenarios.append(run_scenario(browser, mode, viewport, ctx.ref_dir, port))
                ctx.narrow = run_narrow(browser, ctx.ref_dir)
            finally:
                browser.close()
    except Exception as exc:
        for mode in MODES:
            for viewport in VIEWPORTS:
                scenario = Scenario(mode, viewport)
                scenario.error = "浏览器启动失败：%s: %s" % (type(exc).__name__, exc)
                ctx.scenarios.append(scenario)
    finally:
        server.shutdown()
        server.server_close()


def main():
    _reconfigure_streams()
    ctx = Context(TASK_DIR)
    ctx.load()
    run_scenarios(ctx)

    results = []
    for check_id, group, name, func in CHECKS:
        try:
            ok, measured = func(ctx)
        except Exception as exc:
            ok = False
            measured = "检查时出错：%s: %s" % (type(exc).__name__, exc)
        results.append((check_id, group, name, ok, measured))

    structural = [item for item in results if item[1] == "结构"]
    criteria = [item for item in results if item[1] != "结构"]
    visual = [item for item in criteria if item[1] == "视觉"]
    functional = [item for item in criteria if item[1] == "功能"]
    quantitative = [item for item in criteria if item[1] == "定量"]

    print("苇浪坪音乐节海报设计稿复刻 · 自动判定（04-rubric/check.py）")
    print("场景：%s" % "、".join(scenario.label for scenario in ctx.scenarios))
    print("结构检查 %d 条、判据 %d 条（视觉 %d / 功能 %d / 定量 %d）、断言 %d 次"
          % (len(structural), len(criteria), len(visual), len(functional), len(quantitative), len(results)))
    for scenario in ctx.scenarios:
        if scenario.error:
            print("场景异常：%s：%s" % (scenario.label, scenario.error))

    print("== 结构检查 ==")
    for check_id, _group, name, ok, measured in structural:
        print("[%s] %s %s | 实测：%s" % ("PASS" if ok else "FAIL", check_id, name, measured))
    print("== 判据 ==")
    for check_id, _group, name, ok, measured in criteria:
        print("[%s] %s %s | 实测：%s" % ("PASS" if ok else "FAIL", check_id, name, measured))

    failed = [item for item in results if not item[3]]
    print("== 汇总 ==")
    print("通过 %d / %d，失败 %d" % (len(results) - len(failed), len(results), len(failed)))
    if failed:
        print("失败项：%s" % "、".join(item[0] for item in failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
