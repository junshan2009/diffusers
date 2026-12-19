(function () {
  var style = getComputedStyle(document.documentElement);
  var accent = style.getPropertyValue('--accent').trim();
  var accent2 = style.getPropertyValue('--accent2').trim();
  var ink = style.getPropertyValue('--ink').trim();
  var muted = style.getPropertyValue('--muted').trim();
  var rule = style.getPropertyValue('--rule').trim();
  var bg2 = style.getPropertyValue('--bg2').trim();

  var FONT = "'Instrument Sans', 'PingFang SC', 'Noto Sans CJK SC', 'Microsoft YaHei', sans-serif";

  var baseText = { fontFamily: FONT, color: muted, fontSize: 12 };
  var tooltipBase = {
    backgroundColor: ink,
    borderWidth: 0,
    textStyle: { color: '#fff', fontFamily: FONT, fontSize: 12 },
    appendToBody: true
  };

  /* ---------------- 图 1：理论算力（对数） ---------------- */
  var c1 = echarts.init(document.getElementById('chart-compute'), null, { renderer: 'svg' });
  c1.setOption({
    animation: false,
    color: [accent2, accent],
    grid: { left: 96, right: 32, top: 44, bottom: 28 },
    legend: {
      top: 0, left: 0, itemWidth: 10, itemHeight: 10, itemGap: 18,
      textStyle: { fontFamily: FONT, fontSize: 12, color: ink }
    },
    tooltip: Object.assign({
      trigger: 'axis',
      axisPointer: { type: 'shadow', shadowStyle: { color: bg2 } },
      valueFormatter: function (v) { return v + ' TFLOPS'; }
    }, tooltipBase),
    xAxis: {
      type: 'value',
      name: 'TFLOPS',
      nameTextStyle: baseText,
      axisLabel: { formatter: '{value}', color: muted, fontFamily: FONT, fontSize: 11 },
      axisLine: { show: false },
      axisTick: { show: false },
      splitLine: { lineStyle: { color: rule, type: 'dashed' } }
    },
    yAxis: {
      type: 'category',
      data: ['FP64 双精度', 'FP32 单精度', 'FP16 张量核心'],
      axisLabel: { color: ink, fontFamily: FONT, fontSize: 12 },
      axisLine: { lineStyle: { color: rule } },
      axisTick: { show: false }
    },
    series: [
      {
        name: 'Tesla V100 32GB',
        type: 'bar',
        barWidth: 14,
        itemStyle: { borderRadius: [0, 2, 2, 0] },
        label: {
          show: true, position: 'right', distance: 6,
          formatter: function (p) { return p.value; },
          color: ink, fontFamily: FONT, fontSize: 11, fontWeight: 'bold'
        },
        data: [7.8, 15.7, 125]
      },
      {
        name: 'RTX 4090',
        type: 'bar',
        barWidth: 14,
        itemStyle: { borderRadius: [0, 2, 2, 0] },
        label: {
          show: true, position: 'right', distance: 6,
          formatter: function (p) { return p.value; },
          color: ink, fontFamily: FONT, fontSize: 11, fontWeight: 'bold'
        },
        data: [1.3, 82.6, 330.3]
      }
    ]
  });
  window.addEventListener('resize', function () { c1.resize(); });

  /* ---------------- 图 2：实测加速倍数 ---------------- */
  var speedupData = [
    { n: 'Llama 8B 生成', v: 1.40 },
    { n: 'gpt-oss 20B 生成', v: 1.75 },
    { n: 'ResNet50 FP16 训练', v: 2.44 },
    { n: 'ResNet50 FP32 训练', v: 2.88 },
    { n: 'Octane 渲染', v: 4.06 },
    { n: 'LuxMark 渲染', v: 4.45 },
    { n: 'gpt-oss 20B 提示处理', v: 5.39 },
    { n: 'Blender 渲染', v: 5.84 },
    { n: 'Redshift 渲染', v: 7.10 },
    { n: 'V-Ray 渲染', v: 11.00 }
  ];

  var c2 = echarts.init(document.getElementById('chart-speedup'), null, { renderer: 'svg' });
  c2.setOption({
    animation: false,
    grid: { left: 168, right: 64, top: 18, bottom: 34 },
    tooltip: Object.assign({
      trigger: 'axis',
      axisPointer: { type: 'shadow', shadowStyle: { color: bg2 } },
      valueFormatter: function (v) { return v.toFixed(2) + '×'; }
    }, tooltipBase),
    xAxis: {
      type: 'value',
      name: '加速倍数（V100 = 1.0）',
      nameLocation: 'middle',
      nameGap: 26,
      nameTextStyle: baseText,
      axisLabel: { formatter: '{value}×', color: muted, fontFamily: FONT, fontSize: 11 },
      axisLine: { show: false },
      axisTick: { show: false },
      splitLine: { lineStyle: { color: rule, type: 'dashed' } }
    },
    yAxis: {
      type: 'category',
      data: speedupData.map(function (d) { return d.n; }),
      axisLabel: { color: ink, fontFamily: FONT, fontSize: 11.5 },
      axisLine: { lineStyle: { color: rule } },
      axisTick: { show: false }
    },
    series: [{
      name: 'RTX 4090 相对 V100',
      type: 'bar',
      barWidth: 15,
      itemStyle: {
        borderRadius: [0, 2, 2, 0],
        color: function (p) {
          return p.value >= 3 ? accent : accent + 'aa';
        }
      },
      label: {
        show: true, position: 'right', distance: 6,
        formatter: function (p) { return p.value.toFixed(2) + '×'; },
        color: ink, fontFamily: FONT, fontSize: 11, fontWeight: 'bold'
      },
      data: speedupData.map(function (d) { return d.v; }),
      markLine: {
        silent: true,
        symbol: 'none',
        lineStyle: { color: accent2, type: 'dashed', width: 1 },
        label: {
          formatter: 'V100 基准 1.0×',
          position: 'end',
          color: accent2,
          fontFamily: FONT,
          fontSize: 10
        },
        data: [{ xAxis: 1 }]
      }
    }]
  });
  window.addEventListener('resize', function () { c2.resize(); });

  /* ---------------- 图 3：LLM 吞吐（对数） ---------------- */
  var c3 = echarts.init(document.getElementById('chart-llm'), null, { renderer: 'svg' });
  c3.setOption({
    animation: false,
    color: [accent2, accent],
    grid: { left: 60, right: 32, top: 52, bottom: 40 },
    legend: {
      top: 0, left: 0, itemWidth: 10, itemHeight: 10, itemGap: 18,
      textStyle: { fontFamily: FONT, fontSize: 12, color: ink }
    },
    tooltip: Object.assign({
      trigger: 'axis',
      axisPointer: { type: 'shadow', shadowStyle: { color: bg2 } },
      valueFormatter: function (v) { return v + ' tokens/s'; }
    }, tooltipBase),
    xAxis: {
      type: 'category',
      data: ['gpt-oss 20B\n提示处理 pp2048', 'gpt-oss 20B\n生成 tg128', 'Llama 8B Q4_0\n生成'],
      axisLabel: { color: ink, fontFamily: FONT, fontSize: 11.5, lineHeight: 16 },
      axisLine: { lineStyle: { color: rule } },
      axisTick: { show: false }
    },
    yAxis: {
      type: 'log',
      logBase: 10,
      name: 'tokens/s（对数）',
      nameTextStyle: baseText,
      axisLabel: { color: muted, fontFamily: FONT, fontSize: 11 },
      axisLine: { show: false },
      axisTick: { show: false },
      splitLine: { lineStyle: { color: rule, type: 'dashed' } }
    },
    series: [
      {
        name: 'Tesla V100 32GB',
        type: 'bar',
        barWidth: 30,
        barGap: '20%',
        itemStyle: { borderRadius: [2, 2, 0, 0] },
        label: {
          show: true, position: 'top',
          formatter: function (p) { return p.value; },
          color: ink, fontFamily: FONT, fontSize: 11, fontWeight: 'bold'
        },
        data: [2436, 151, 128]
      },
      {
        name: 'RTX 4090',
        type: 'bar',
        barWidth: 30,
        itemStyle: { borderRadius: [2, 2, 0, 0] },
        label: {
          show: true, position: 'top',
          formatter: function (p) { return p.value; },
          color: ink, fontFamily: FONT, fontSize: 11, fontWeight: 'bold'
        },
        data: [13127, 264, 179]
      }
    ]
  });
  window.addEventListener('resize', function () { c3.resize(); });

  /* ---------------- 图 4：每瓦性能相对指数 ---------------- */
  var effData = [
    { n: '逐字生成（tokens/瓦）', v: 0.97 },
    { n: '提示处理（tokens/瓦）', v: 2.99 },
    { n: '渲染（Blender 分数/瓦）', v: 3.25 }
  ];

  var c4 = echarts.init(document.getElementById('chart-efficiency'), null, { renderer: 'svg' });
  c4.setOption({
    animation: false,
    grid: { left: 186, right: 60, top: 16, bottom: 40 },
    tooltip: Object.assign({
      trigger: 'axis',
      axisPointer: { type: 'shadow', shadowStyle: { color: bg2 } },
      valueFormatter: function (v) { return v.toFixed(2) + '×'; }
    }, tooltipBase),
    xAxis: {
      type: 'value',
      name: '相对能效指数（V100 = 1.0）',
      nameLocation: 'middle',
      nameGap: 28,
      nameTextStyle: baseText,
      min: 0,
      max: 3.6,
      axisLabel: { formatter: '{value}×', color: muted, fontFamily: FONT, fontSize: 11 },
      axisLine: { show: false },
      axisTick: { show: false },
      splitLine: { lineStyle: { color: rule, type: 'dashed' } }
    },
    yAxis: {
      type: 'category',
      data: effData.map(function (d) { return d.n; }),
      axisLabel: { color: ink, fontFamily: FONT, fontSize: 11.5 },
      axisLine: { lineStyle: { color: rule } },
      axisTick: { show: false }
    },
    series: [{
      name: '每瓦性能',
      type: 'bar',
      barWidth: 20,
      itemStyle: {
        borderRadius: [0, 2, 2, 0],
        color: function (p) { return p.value >= 1 ? accent : accent2; }
      },
      label: {
        show: true, position: 'right', distance: 6,
        formatter: function (p) { return p.value.toFixed(2) + '×'; },
        color: ink, fontFamily: FONT, fontSize: 11, fontWeight: 'bold'
      },
      data: effData.map(function (d) { return d.v; }),
      markLine: {
        silent: true,
        symbol: 'none',
        lineStyle: { color: accent2, type: 'dashed', width: 1 },
        label: {
          formatter: '持平线',
          position: 'start',
          color: accent2,
          fontFamily: FONT,
          fontSize: 10
        },
        data: [{ xAxis: 1 }]
      }
    }]
  });
  window.addEventListener('resize', function () { c4.resize(); });

  /* 视图尺寸变化（如打印）时重绘 */
  window.addEventListener('beforeprint', function () {
    c1.resize(); c2.resize(); c3.resize(); c4.resize();
  });
})();
