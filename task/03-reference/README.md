# 苇浪坪音乐节海报设计稿复刻 · 参考成品

把 1200×720 的夏季音乐节横版海报设计稿复刻成网页：七个图层按标注表定位并按层叠顺序叠放，
切场次时主标题、日期地点条、票种表三行与合计余票一起变，余票为 0 的行置灰并标「售罄」，
辅助线开关叠出各图层包围盒与图层名。零构建、零外链，不联网。

## 启动

方式一（双击）：直接用浏览器打开本目录下的 `index.html`。

方式二（本地服务）：在本目录的上一级（`task/`）运行

```
python -m http.server 4173 --directory 03-reference
```

然后打开 `http://127.0.0.1:4173/`。

两种方式都只用仓库内的文件，不需要安装任何依赖。

## 构建

没有构建步骤：页面用经典 `<script src>` 加载 `src/poster-data.js` 与 `assets/poster.js`，样式在 `assets/poster.css`。

运行数据由生成脚本产出：设计稿、标注表与票种 CSV 由脚本写出，页面票种数据由脚本解析它刚写出的 `ticket_tiers.csv` 文本得到
（不是从磁盘读回，所以改票种数字要改脚本里的常量）：

```
python tools/gen_design.py
```

在 `task/` 下运行；脚本不读时钟、不联网、不用随机数，重复运行产物逐字节相同。
改票种数字或文案时改 `tools/gen_design.py` 里的常量再重跑，不要手改 `ticket_tiers.csv` 或 `src/poster-data.js`。

## 文件

| 文件 | 内容 |
|---|---|
| `index.html` | 无脚本提示、工具条、画板容器、两个 SVG 形状图层与五个文字图层容器 |
| `src/poster-data.js` | 页面运行数据（由 `tools/gen_design.py` 生成） |
| `assets/poster.css` | 画板与图层定位、字号、色值、底板与描边、票种表与辅助线样式 |
| `assets/poster.js` | 场次渲染、票种表渲染、余票与合计余票计算、辅助线开关 |

## 口径

- 画板 1200×720，设计稿用户单位 1:1 CSS px，不缩放、不写响应式；图层容器 `pointer-events: none`。
- 图形是页面里的 SVG 与文字节点，页面内没有 `img`、不用位图；头部带 `<link rel="icon" href="data:,">`。
- 票种表由 `src/poster-data.js` 渲染：每行余票 = quota − sold，合计余票为该场次三行之和。
- 底板描边 1 像素，页面用 inset box-shadow、设计稿用向内收 0.5 的 SVG stroke，两者可见外沿一致。
- 工具条在画板上方。纵向滚动条不占布局宽度（`scrollbar-width: none`），
  这样 1200 宽视口下画板不会被滚动条挤出一条横向滚动条；页面仍可纵向滚动。
- 画板容器固定 1200 宽、用 `margin: 0 auto` 居中：窄于 1200px 的视口下画板左缘仍在文档 x=0，横向滚动能滚到左缘。
