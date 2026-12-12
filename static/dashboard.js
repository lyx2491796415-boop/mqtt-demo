if (!window.Vue) {
  document.querySelector('#app > p').textContent = '看板加载失败，请刷新页面重试。';
} else {
  Vue.createApp({
    setup() {
      const { ref, computed, nextTick, onMounted, onBeforeUnmount } = Vue;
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
      const sending = ref(false);
      const commandStatus = ref('');
      const theme = ref(document.documentElement.getAttribute('data-theme') || 'dark');
      const alerts = ref([]);
      const alertsTotal = ref(0);
      const todayAlerts = ref(null);
      const onlineCount = computed(() => devices.value.filter(device => device.status === 'online').length);
      const commands = [
        { name: 'reboot', label: '重启设备' },
        { name: 'blink', label: '闪一下灯' },
        { name: 'report_now', label: '立即上报' }
      ];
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
        await loadAlerts();
      }

      // 告警历史：表格取最近 20 条；今日数量交给后端 SQL 统计，不在前端翻页数。
      async function loadAlerts() {
        try {
          const now = new Date();
          const start = new Date(now.getFullYear(), now.getMonth(), now.getDate());
          const end = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1);
          const [recent, today] = await Promise.all([
            getJson('/api/alerts?limit=20'),
            getJson(
              '/api/alerts?limit=1&since=' + encodeURIComponent(start.toISOString()) +
              '&until=' + encodeURIComponent(end.toISOString())
            )
          ]);
          alerts.value = recent.items;
          alertsTotal.value = recent.total;
          todayAlerts.value = today.total;
        } catch {
          alerts.value = [];
          alertsTotal.value = 0;
          todayAlerts.value = null;
        }
      }

      function formatTime(iso) {
        if (!iso) return '—';
        const d = new Date(iso);
        return isNaN(d) ? iso : d.toLocaleString('zh-CN', { hour12: false });
      }

      function formatDuration(seconds) {
        const s = Number(seconds) || 0;
        if (s < 60) return `${s} 秒`;
        const m = Math.floor(s / 60);
        const rest = s % 60;
        return rest ? `${m} 分 ${rest} 秒` : `${m} 分钟`;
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
          // 图表颜色跟随主题：暗色下坐标轴文字和提示框要反色，否则看不清
          const isDark = theme.value === 'dark';
          const axisColor = isDark ? '#9ab0b6' : '#526970';
          const textColor = isDark ? '#e3edef' : '#172b32';
          const tempColor = isDark ? '#f2bd78' : '#874700';
          const humiColor = isDark ? '#7aa8ff' : '#315fbd';
          const axisLine = { lineStyle: { color: isDark ? '#2a3b44' : '#d5e3e5' } };
          const axisLabel = { color: axisColor };

          chart.setOption({
            backgroundColor: 'transparent',
            animation: !window.matchMedia('(prefers-reduced-motion: reduce)').matches,
            tooltip: {
              trigger: 'axis',
              backgroundColor: isDark ? '#17222a' : '#ffffff',
              borderColor: isDark ? '#2a3b44' : '#d5e3e5',
              textStyle: { color: textColor }
            },
            legend: { data: ['温度', '湿度'], textStyle: { color: textColor } },
            grid: { left: 52, right: 52, bottom: 36, top: 58 },
            xAxis: { type: 'time', axisLine, axisLabel, splitLine: axisLine },
            yAxis: [
              { type: 'value', name: '温度 °C', scale: true, axisLine, axisLabel,
                nameTextStyle: { color: axisColor }, splitLine: axisLine },
              { type: 'value', name: '湿度 %', scale: true, axisLine, axisLabel,
                nameTextStyle: { color: axisColor }, splitLine: axisLine }
            ],
            series: [
              { name: '温度', type: 'line', showSymbol: items.length <= 100, symbolSize: 5, connectNulls: false, ...sampling,
                data: tempData, color: tempColor },
              { name: '湿度', type: 'line', showSymbol: items.length <= 100, symbolSize: 5, connectNulls: false, yAxisIndex: 1, ...sampling,
                data: humiData, color: humiColor }
            ]
          }, true);
          truncated.value = result.truncated;
        } catch {
          if (request === historyRequest) historyMessage.value = '曲线加载失败，请再次点击设备重试。';
        }
      }

      // 下发命令：POST 之后轮询状态，最多等 5 秒看设备有没有回执。
      async function send(name) {
        if (!selected.value || sending.value) return;
        const label = (commands.find(c => c.name === name) || {}).label || name;
        sending.value = true;
        commandStatus.value = `正在发送「${label}」…`;
        try {
          const res = await fetch(
            '/api/devices/' + encodeURIComponent(selected.value) + '/command',
            {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ command: name })
            }
          );
          if (!res.ok) throw new Error(res.status);
          const { cmd_id } = await res.json();
          commandStatus.value = '已发出，等待设备确认…';

          for (let i = 0; i < 10; i += 1) {
            await new Promise(resolve => setTimeout(resolve, 500));
            const state = await getJson('/api/commands/' + cmd_id);
            if (state.status === 'ok') {
              commandStatus.value = `✅ 设备已确认：${state.detail || '执行完成'}`;
              return;
            }
            if (state.status === 'error' || state.status === 'failed') {
              commandStatus.value = `⚠️ 执行失败：${state.detail || '未知原因'}`;
              return;
            }
          }
          commandStatus.value = '命令已发出，但设备 5 秒内没有回执（可能离线）';
        } catch {
          commandStatus.value = '发送失败，请重试';
        } finally {
          sending.value = false;
        }
      }

      // 主题切换：写进 data-theme 和 localStorage，刷新后保持。
      // ECharts 的颜色写在配置里，切主题要重画一次曲线，否则还是旧配色。
      function toggleTheme() {
        theme.value = theme.value === 'dark' ? 'light' : 'dark';
        document.documentElement.setAttribute('data-theme', theme.value);
        localStorage.setItem('iot-theme', theme.value);
        if (selected.value && chart) {
          chart.dispose();
          chart = null;
          select(selected.value);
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
        commands, send, sending, commandStatus,
        theme, toggleTheme,
        alerts, alertsTotal, todayAlerts, onlineCount, formatTime, formatDuration,
        refresh: () => { clearTimeout(timer); refresh(); },
        reading: (value) => value == null ? '—' : value
      };
    }
  }).mount('#app');
}
