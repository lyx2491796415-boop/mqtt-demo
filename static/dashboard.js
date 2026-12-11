if (!window.Vue) {
  document.querySelector('#app > p').textContent = '看板加载失败，请刷新页面重试。';
} else {
  Vue.createApp({
    setup() {
      const { ref, nextTick, onMounted, onBeforeUnmount } = Vue;
      const devices = ref([]), loading = ref(true), error = ref(''), refreshedAt = ref('');
      const selected = ref(''), historyMessage = ref(''), plot = ref(null);
      const ranges = [
        { label: '15 分钟', minutes: 15, limit: 500 },
        { label: '1 小时', minutes: 60, limit: 2000 },
        { label: '6 小时', minutes: 360, limit: 3000 }
      ];
      const activeRange = ref(ranges[0]);
      const truncated = ref(false);
      const pointCount = ref(0);
      let chart, timer, historyRequest;

      async function getJson(url) {
        const response = await fetch(url, { cache: 'no-store', signal: AbortSignal.timeout(8000) });
        if (!response.ok) throw new Error(response.status);
        return response.json();
      }

      async function refresh() {
        if (loading.value && timer) return;
        loading.value = true;
        error.value = '';
        try {
          devices.value = (await getJson('/api/devices')).items;
          refreshedAt.value = new Date().toLocaleTimeString('zh-CN');
        } catch {
          error.value = '设备列表加载失败，请点击刷新重试。';
        } finally {
          loading.value = false;
          timer = setTimeout(refresh, 10000);
        }
      }

      // 断线空白填充：相邻两点相隔超过这个秒数，就认为中间「没有数据」，
      // 插入一个 null 点。ECharts 折线默认 connectNulls:false，线会在那里断开，
      // 而不是拉一条斜直线假装数据是连续的。
      const GAP_SECONDS = 30;

      function buildSeries(items, pick, gapSeconds) {
        const points = [];
        let prev = null;
        for (const row of items) {
          const t = Date.parse(row.ts);
          if (prev !== null && (t - prev) / 1000 > gapSeconds) {
            points.push([(prev + t) / 2, null]);
          }
          points.push([t, pick(row)]);
          prev = t;
        }
        return points;
      }

      async function select(id) {
        selected.value = id;
        const { label, minutes, limit } = activeRange.value;
        const request = historyRequest = Symbol();
        truncated.value = false;
        historyMessage.value = '正在加载…';
        try {
          const result = await getJson('/api/devices/' + encodeURIComponent(id) + `/telemetry?minutes=${minutes}&limit=${limit}`);
          if (request !== historyRequest) return;
          const { items } = result;
          if (!items.length) {
            historyMessage.value = `最近 ${label}暂无上报数据。`;
            return;
          }
          if (!window.echarts) throw new Error('ECharts unavailable');
          historyMessage.value = '';
          await nextTick();
          if (request !== historyRequest) return;
          chart ??= echarts.init(plot.value);
          chart.resize();
          // 抽样只在点数确实很多时才开。
          // 注意：lttb 遇到我们为断线插入的 null 点可能画不出线，
          // 而后端已把长区间聚合成 ~360 点，所以这里按「实际点数」判断，
          // 不按时间档判断。
          const sampling = items.length > 1500 ? { sampling: 'lttb' } : {};
          // 第二个参数 true = notMerge：整份配置重建，旧坐标轴和旧 sampling 不会残留。
          // 比先 clear() 再 setOption 少一次空白闪烁。
          // 聚合后，相邻时间桶的间隔是 bucket 秒。跳过一个桶才需要断线。
          const gapSeconds = result.bucket || GAP_SECONDS;
          const tempData = buildSeries(items, row => row.temp, gapSeconds);
          const humiData = buildSeries(items, row => row.humi, gapSeconds);
          pointCount.value = items.length;
          chart.setOption({
            tooltip: { trigger: 'axis' },
            legend: { data: ['温度', '湿度'] },
            grid: { left: 52, right: 52, bottom: 36, top: 58 },
            xAxis: { type: 'time' },
            yAxis: [{ type: 'value', name: '温度 °C', scale: true },
                    { type: 'value', name: '湿度 %', scale: true }],
            series: [
              { name: '温度', type: 'line', showSymbol: items.length <= 100, symbolSize: 5, connectNulls: false, ...sampling,
                data: tempData, color: '#00796b' },
              { name: '湿度', type: 'line', showSymbol: items.length <= 100, symbolSize: 5, connectNulls: false, yAxisIndex: 1, ...sampling,
                data: humiData, color: '#315fbd' }
            ]
          }, true);
          truncated.value = result.truncated;
        } catch {
          if (request === historyRequest) historyMessage.value = '曲线加载失败，请再次点击设备重试。';
        }
      }

      function changeRange(range) {
        activeRange.value = range;
        select(selected.value);
      }

      function relative(ts) {
        const seconds = Math.max(0, Math.floor((Date.now() - Date.parse(ts)) / 1000));
        if (seconds < 60) return '刚刚';
        if (seconds < 3600) return Math.floor(seconds / 60) + ' 分钟前';
        if (seconds < 86400) return Math.floor(seconds / 3600) + ' 小时前';
        return Math.floor(seconds / 86400) + ' 天前';
      }

      function resize() { chart?.resize(); }
      onMounted(() => {
        refresh();
        window.addEventListener('resize', resize);
      });
      onBeforeUnmount(() => {
        clearTimeout(timer);
        window.removeEventListener('resize', resize);
        chart?.dispose();
      });
      return {
        devices, loading, error, refreshedAt, selected, historyMessage, plot, select, relative,
        ranges, activeRange, changeRange, truncated, pointCount,
        refresh: () => { clearTimeout(timer); refresh(); },
        reading: (value) => value == null ? '—' : value
      };
    }
  }).mount('#app');
}
