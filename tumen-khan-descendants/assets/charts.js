(function () {
  var style = getComputedStyle(document.documentElement);
  var accent = style.getPropertyValue('--accent').trim();
  var accent2 = style.getPropertyValue('--accent2').trim();
  var ink = style.getPropertyValue('--ink').trim();
  var muted = style.getPropertyValue('--muted').trim();
  var rule = style.getPropertyValue('--rule').trim();
  var bg2 = style.getPropertyValue('--bg2').trim();

  // ---------- Mermaid ----------
  if (window.mermaid) {
    window.mermaid.initialize({ startOnLoad: true, theme: 'neutral', securityLevel: 'loose' });
  }

  // ---------- Chart: 生卒与在位年代 ----------
  var el = document.getElementById('chart-lifelines');
  if (!el || !window.echarts) { return; }

  // life: 生平跨度；rule: 在位/受封主政时期
  var people = [
    { name: '图们汗', life: [1539, 1592], rule: [1558, 1592], note: '扎萨克图汗，1558 年即位' },
    { name: '布延', life: [1556, 1604], rule: [1592, 1604], note: '彻辰汗，1592 年继位' },
    { name: '林丹汗', life: [1592, 1634], rule: [1604, 1634], note: '库图克图汗，1604 年十三岁即位' },
    { name: '额哲', life: null, rule: [1635, 1641], note: '生年失载；1635 年归降受封察哈尔亲王，1641 年病逝无嗣' },
    { name: '阿布奈', life: [1635, 1675], rule: [1641, 1669], note: '林丹汗遗腹子；1641 年袭亲王，1669 年革爵禁锢，1675 年被绞死' },
    { name: '布尔尼', life: [1650, 1675], rule: [1659, 1675], note: '约 1650 年生（1675 年死时 25 岁）；1659 年袭亲王，1675 年起兵败死' }
  ];

  var data = [];
  people.forEach(function (p, i) {
    if (p.life) { data.push({ value: [i, p.life[0], p.life[1], 0], person: p }); }
    data.push({ value: [i, p.rule[0], p.rule[1], 1], person: p });
  });

  var chart = echarts.init(el, null, { renderer: 'svg' });
  chart.setOption({
    animation: false,
    grid: { left: 90, right: 40, top: 40, bottom: 46 },
    tooltip: {
      appendToBody: true,
      trigger: 'item',
      formatter: function (params) {
        var p = params.data.person;
        var lifeStr = p.life ? (p.life[0] + '–' + p.life[1]) : '生年失载';
        var ruleStr = p.rule[0] + '–' + p.rule[1];
        return '<strong>' + p.name + '</strong><br/>生平：' + lifeStr +
          '<br/>在位/主政：' + ruleStr +
          '<br/><span style="color:' + muted + '">' + p.note + '</span>';
      }
    },
    xAxis: {
      type: 'value',
      min: 1530,
      max: 1685,
      interval: 15,
      axisLabel: { color: muted, fontFamily: 'Gloock, serif', formatter: '{value}' },
      axisLine: { lineStyle: { color: rule } },
      splitLine: { lineStyle: { color: rule, opacity: 0.5 } }
    },
    yAxis: {
      type: 'category',
      inverse: true,
      data: people.map(function (p) { return p.name; }),
      axisLabel: { color: ink, fontWeight: 600, fontSize: 13 },
      axisLine: { lineStyle: { color: rule } },
      axisTick: { show: false },
      splitLine: { show: false }
    },
    series: [{
      type: 'custom',
      data: data,
      encode: { x: [1, 2], y: 0 },
      renderItem: function (params, api) {
        var yIdx = api.value(0);
        var kind = api.value(3);
        var start = api.coord([api.value(1), yIdx]);
        var end = api.coord([api.value(2), yIdx]);
        var band = api.size([0, 1])[1];
        var h = kind === 0 ? Math.min(24, band * 0.42) : Math.min(12, band * 0.22);
        return {
          type: 'rect',
          shape: {
            x: start[0],
            y: start[1] - h / 2,
            width: Math.max(end[0] - start[0], 2),
            height: h,
            r: kind === 0 ? 3 : 2
          },
          style: {
            fill: kind === 0 ? accent2 + '4d' : accent,
            stroke: kind === 0 ? accent2 : 'none',
            lineWidth: 1
          }
        };
      },
      markLine: {
        symbol: 'none',
        lineStyle: { color: muted, type: 'dashed', width: 1.2 },
        label: {
          color: muted,
          fontSize: 11,
          position: 'insideEndTop',
          formatter: function (p) { return p.name; }
        },
        data: [
          { xAxis: 1635, name: '1635 献玺归降' },
          { xAxis: 1675, name: '1675 削爵' }
        ]
      }
    }]
  });

  window.addEventListener('resize', function () { chart.resize(); });
})();
