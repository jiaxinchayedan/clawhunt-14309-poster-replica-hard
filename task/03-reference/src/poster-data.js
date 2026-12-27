/* 苇浪坪音乐节海报运行数据 —— 由 tools/gen_design.py 生成，请勿手改。
   票种数字与 02-inputs/ticket_tiers.csv 一致；余票与合计余票由页面按 quota - sold 现算。 */
window.POSTER_DATA = {
  "artboard": {
    "width": 1200,
    "height": 720
  },
  "layers": [
    {
      "id": "bg",
      "name": "背景底色",
      "kind": "shape",
      "box": {
        "x": 0,
        "y": 0,
        "w": 1200,
        "h": 720
      },
      "z": 1
    },
    {
      "id": "slant",
      "name": "斜切色块",
      "kind": "shape",
      "box": {
        "x": 0,
        "y": 290,
        "w": 1200,
        "h": 430
      },
      "z": 2
    },
    {
      "id": "title",
      "name": "主标题",
      "kind": "text",
      "box": {
        "x": 64,
        "y": 28,
        "w": 620,
        "h": 204
      },
      "z": 7
    },
    {
      "id": "subtitle",
      "name": "副标题",
      "kind": "text",
      "box": {
        "x": 64,
        "y": 240,
        "w": 500,
        "h": 46
      },
      "z": 6
    },
    {
      "id": "datebar",
      "name": "日期地点条",
      "kind": "text",
      "box": {
        "x": 700,
        "y": 64,
        "w": 436,
        "h": 104
      },
      "z": 5
    },
    {
      "id": "tiers",
      "name": "三行票种表",
      "kind": "text",
      "box": {
        "x": 64,
        "y": 420,
        "w": 560,
        "h": 280
      },
      "z": 3
    },
    {
      "id": "organizer",
      "name": "主办方条",
      "kind": "text",
      "box": {
        "x": 660,
        "y": 600,
        "w": 476,
        "h": 60
      },
      "z": 4
    }
  ],
  "stackingOrder": [
    "bg",
    "slant",
    "tiers",
    "organizer",
    "datebar",
    "subtitle",
    "title"
  ],
  "soldOut": {
    "color": "#6B655C",
    "plate": "#D9D3C7",
    "label": "售罄"
  },
  "copy": {
    "subtitle": "夏末的芦苇、晚风与两夜现场",
    "organizer": "主办：苇浪坪音乐节组委会｜协办：苇浪坪管理处"
  },
  "sessions": [
    {
      "id": "fri",
      "label": "8月27日 周五",
      "titleName": "苇浪坪音乐节",
      "titleTag": "周五夜场",
      "dateLine": "2027.08.27（周五）18:30 开场",
      "venueLine": "苇浪坪 · 露天草坪"
    },
    {
      "id": "sat",
      "label": "8月28日 周六",
      "titleName": "苇浪坪音乐节",
      "titleTag": "周六夜场",
      "dateLine": "2027.08.28（周六）18:30 开场",
      "venueLine": "苇浪坪 · 露天草坪"
    }
  ],
  "tiers": [
    {
      "session": "fri",
      "tier": "学生票",
      "price_yuan": 199,
      "quota": 300,
      "sold": 300
    },
    {
      "session": "fri",
      "tier": "标准票",
      "price_yuan": 299,
      "quota": 400,
      "sold": 187
    },
    {
      "session": "fri",
      "tier": "尊享票",
      "price_yuan": 499,
      "quota": 120,
      "sold": 64
    },
    {
      "session": "sat",
      "tier": "学生票",
      "price_yuan": 219,
      "quota": 300,
      "sold": 241
    },
    {
      "session": "sat",
      "tier": "标准票",
      "price_yuan": 319,
      "quota": 400,
      "sold": 400
    },
    {
      "session": "sat",
      "tier": "尊享票",
      "price_yuan": 529,
      "quota": 120,
      "sold": 120
    }
  ]
};
