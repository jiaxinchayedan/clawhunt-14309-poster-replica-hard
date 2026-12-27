/* 苇浪坪音乐节海报设计稿复刻 —— 页面逻辑。
   数据来自 src/poster-data.js（由 tools/gen_design.py 生成）：
   - 票种表三行由数据渲染，每行余票 = quota - sold，合计余票为该场次三行之和；
   - 余票为 0 的行加 is-soldout 类（置灰并标「售罄」），未售罄行样式不变；
   - 切场次时主标题、日期地点条、票种表三行与合计余票一起换；
   - 辅助线开关叠出各图层包围盒与图层名。
   经典脚本，无构建、无外部依赖。 */
(function () {
  'use strict';

  var data = window.POSTER_DATA;
  var artboard = document.getElementById('artboard');
  var sessionGroup = document.getElementById('session-group');
  var guideToggle = document.getElementById('guide-toggle');
  var guidesBox = document.getElementById('guides');

  if (!data || !artboard || !sessionGroup || !guideToggle || !guidesBox) {
    return;
  }

  var layerNodes = {
    title: document.getElementById('layer-title'),
    subtitle: document.getElementById('layer-subtitle'),
    datebar: document.getElementById('layer-datebar'),
    tiers: document.getElementById('layer-tiers'),
    organizer: document.getElementById('layer-organizer')
  };

  function make(tag, className, text) {
    var node = document.createElement(tag);
    if (className) {
      node.className = className;
    }
    if (text !== undefined && text !== null) {
      node.textContent = String(text);
    }
    return node;
  }

  function clear(node) {
    while (node.firstChild) {
      node.removeChild(node.firstChild);
    }
  }

  function findSession(sessionId) {
    for (var i = 0; i < data.sessions.length; i += 1) {
      if (data.sessions[i].id === sessionId) {
        return data.sessions[i];
      }
    }
    return null;
  }

  function tiersOf(sessionId) {
    var rows = [];
    for (var i = 0; i < data.tiers.length; i += 1) {
      if (data.tiers[i].session === sessionId) {
        rows.push(data.tiers[i]);
      }
    }
    return rows;
  }

  /* 固定文案：副标题与主办方条不随场次变化。 */
  function renderStaticCopy() {
    clear(layerNodes.subtitle);
    layerNodes.subtitle.appendChild(make('span', 'subtitle-line', data.copy.subtitle));
    clear(layerNodes.organizer);
    layerNodes.organizer.appendChild(make('span', 'organizer-line', data.copy.organizer));
  }

  function renderTitle(session) {
    clear(layerNodes.title);
    layerNodes.title.appendChild(make('span', 'title-line', session.titleName));
    layerNodes.title.appendChild(make('span', 'title-line', session.titleTag));
  }

  function renderDateBar(session) {
    clear(layerNodes.datebar);
    layerNodes.datebar.appendChild(make('span', 'date-line', session.dateLine));
    layerNodes.datebar.appendChild(make('span', 'venue-line', session.venueLine));
  }

  function renderTiers(sessionId) {
    var rows = tiersOf(sessionId);
    var rowsBox = make('div', 'tier-rows');
    var total = 0;

    for (var i = 0; i < rows.length; i += 1) {
      var tier = rows[i];
      var remaining = tier.quota - tier.sold;
      var soldOut = remaining === 0;
      total += remaining;

      var row = make('div', soldOut ? 'tier-row is-soldout' : 'tier-row');
      row.setAttribute('data-tier', tier.tier);
      row.appendChild(make('span', 'tier-name', tier.tier));
      row.appendChild(make('span', 'tier-price', '¥' + tier.price_yuan));
      row.appendChild(make('span', 'tier-left', '余票 ' + remaining));
      row.appendChild(make('span', 'tier-flag', soldOut ? data.soldOut.label : ''));
      rowsBox.appendChild(row);
    }

    var totalBox = make('div', 'tier-total');
    totalBox.appendChild(make('span', 'tier-total-label', '合计余票'));
    totalBox.appendChild(make('span', 'tier-total-value', String(total)));

    clear(layerNodes.tiers);
    layerNodes.tiers.appendChild(rowsBox);
    layerNodes.tiers.appendChild(totalBox);
  }

  function markPressed(sessionId) {
    var buttons = sessionGroup.querySelectorAll('.session-btn');
    for (var i = 0; i < buttons.length; i += 1) {
      var pressed = buttons[i].getAttribute('data-session') === sessionId;
      buttons[i].setAttribute('aria-pressed', pressed ? 'true' : 'false');
    }
  }

  function renderSession(sessionId) {
    var session = findSession(sessionId);
    if (!session) {
      return;
    }
    renderTitle(session);
    renderDateBar(session);
    renderTiers(sessionId);
    markPressed(sessionId);
    artboard.setAttribute('data-session', sessionId);
  }

  function buildSessionButtons() {
    for (var i = 0; i < data.sessions.length; i += 1) {
      var session = data.sessions[i];
      var button = make('button', 'session-btn', session.label);
      button.type = 'button';
      button.setAttribute('data-session', session.id);
      button.setAttribute('aria-pressed', 'false');
      button.addEventListener('click', (function (id) {
        return function () {
          renderSession(id);
        };
      }(session.id)));
      sessionGroup.appendChild(button);
    }
  }

  function buildGuides() {
    for (var i = 0; i < data.layers.length; i += 1) {
      var layer = data.layers[i];
      var guide = make('div', layer.box.y >= 20 ? 'guide guide--above' : 'guide');
      guide.setAttribute('data-layer', layer.id);
      guide.style.left = layer.box.x + 'px';
      guide.style.top = layer.box.y + 'px';
      guide.style.width = layer.box.w + 'px';
      guide.style.height = layer.box.h + 'px';
      guide.appendChild(make('span', 'guide-label', layer.name));
      guidesBox.appendChild(guide);
    }
  }

  function setGuides(on) {
    artboard.setAttribute('data-guides', on ? 'on' : 'off');
    guideToggle.setAttribute('aria-checked', on ? 'true' : 'false');
  }

  guideToggle.addEventListener('click', function () {
    setGuides(artboard.getAttribute('data-guides') !== 'on');
  });

  buildSessionButtons();
  buildGuides();
  renderStaticCopy();
  renderSession(data.sessions[0].id);
  setGuides(false);
}());
