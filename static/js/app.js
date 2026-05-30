const API_BASE = '/api';

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => document.querySelectorAll(sel);

let charts = {};
let currentSensorId = '';
let currentSensorType = '';
let currentTimeRange = '-1h';
let currentMetrics = null;
let loadDataAbortController = null;

const TYPE_LABELS = { temperature: '温度', humidity: '湿度', pressure: '压力', vibration: '振动' };
const TYPE_COLORS = { temperature: '#ef4444', humidity: '#06b6d4', pressure: '#f59e0b', vibration: '#8b5cf6' };
const SERIES_COLORS = ['#3b82f6', '#10b981', '#f59e0b', '#ef4444', '#8b5cf6', '#06b6d4', '#ec4899', '#84cc16'];

function formatTime(t) {
    if (!t) return '';
    const d = new Date(t);
    return d.toLocaleString('zh-CN', { hour12: false });
}

function formatShortTime(t) {
    if (!t) return '';
    const d = new Date(t);
    return d.toLocaleTimeString('zh-CN', { hour12: false });
}

function formatDuration(seconds) {
    if (seconds == null) return '--';
    if (seconds < 60) return seconds.toFixed(1) + '秒';
    if (seconds < 3600) return (seconds / 60).toFixed(1) + '分钟';
    return (seconds / 3600).toFixed(2) + '小时';
}

async function apiGet(url, signal = null) {
    const res = await fetch(API_BASE + url, { signal });
    if (!res.ok) throw new Error(`请求失败: ${res.status}`);
    return res.json();
}

function setConnectionStatus(status) {
    const dot = $('.status-dot');
    const text = $('#connectionStatus');
    dot.className = 'status-dot';
    if (status === 'ok') { dot.classList.add('connected'); text.textContent = '已连接'; }
    else if (status === 'error') { dot.classList.add('error'); text.textContent = '连接失败'; }
    else { text.textContent = '连接中...'; }
}

function initCharts() {
    const theme = { backgroundColor: 'transparent' };

    charts.timeSeries = echarts.init($('#timeSeriesChart'), null, theme);
    charts.compare = echarts.init($('#compareChart'), null, theme);
    charts.distribution = echarts.init($('#distributionChart'), null, theme);
    charts.volatility = echarts.init($('#volatilityChart'), null, theme);
    charts.steady = echarts.init($('#steadyChart'), null, theme);

    charts.timeSeries.on('datazoom', handleDrilldown);

    window.addEventListener('resize', () => {
        Object.values(charts).forEach(c => c.resize());
    });
}

function getEchartsBaseOption() {
    return {
        backgroundColor: 'transparent',
        textStyle: { color: '#8ba3be' },
        grid: { top: 40, right: 30, bottom: 40, left: 60, containLabel: true },
        tooltip: {
            trigger: 'axis',
            backgroundColor: 'rgba(26,39,54,0.95)',
            borderColor: '#2a4058',
            textStyle: { color: '#e8edf2', fontSize: 12 },
        },
        legend: { textStyle: { color: '#8ba3be' }, top: 8 },
        xAxis: {
            type: 'category',
            axisLine: { lineStyle: { color: '#2a4058' } },
            axisLabel: { color: '#8ba3be', fontSize: 11 },
            splitLine: { show: false },
            data: [],
        },
        yAxis: {
            type: 'value',
            axisLine: { lineStyle: { color: '#2a4058' } },
            axisLabel: { color: '#8ba3be', fontSize: 11 },
            splitLine: { lineStyle: { color: '#1e3044', type: 'dashed' } },
        },
        series: [],
    };
}

function safeRender(chart, option) {
    if (!chart) return;
    chart.clear();
    chart.setOption(option, true, false);
}

function renderTimeSeriesChart(data, anomalyIndices = []) {
    if (!data || data.length === 0) {
        safeRender(charts.timeSeries, { title: { text: '暂无数据', left: 'center', top: 'center', textStyle: { color: '#8ba3be' } } });
        return;
    }

    const times = data.map(d => formatShortTime(d.time));
    const values = data.map(d => d.value);

    const series = [{
        name: '数值',
        type: 'line',
        data: values,
        smooth: true,
        symbol: 'none',
        lineStyle: { width: 2, color: TYPE_COLORS[currentSensorType] || '#3b82f6' },
        areaStyle: {
            color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
                { offset: 0, color: (TYPE_COLORS[currentSensorType] || '#3b82f6') + '40' },
                { offset: 1, color: (TYPE_COLORS[currentSensorType] || '#3b82f6') + '05' },
            ]),
        },
    }];

    if (anomalyIndices && anomalyIndices.length > 0) {
        const anomalyData = values.map((v, i) => anomalyIndices.includes(i) ? v : null);
        series.push({
            name: '异常点',
            type: 'scatter',
            data: anomalyData,
            symbolSize: 12,
            itemStyle: { color: '#ef4444', borderColor: '#fff', borderWidth: 2 },
            emphasis: { scale: true },
        });
    }

    const option = {
        ...getEchartsBaseOption(),
        dataZoom: [
            { type: 'inside', start: 0, end: 100 },
            { type: 'slider', start: 0, end: 100, height: 20, bottom: 8, borderColor: '#2a4058', fillerColor: 'rgba(59,130,246,0.15)', handleStyle: { color: '#3b82f6' } },
        ],
        xAxis: { ...getEchartsBaseOption().xAxis, data: times },
        series,
    };

    safeRender(charts.timeSeries, option);
}

function renderCompareChart(allData) {
    if (!allData || allData.length === 0) {
        safeRender(charts.compare, { title: { text: '暂无数据', left: 'center', top: 'center', textStyle: { color: '#8ba3be' } } });
        return;
    }

    const grouped = {};
    allData.forEach(d => {
        if (!grouped[d.sensor_id]) grouped[d.sensor_id] = [];
        grouped[d.sensor_id].push(d);
    });

    const allTimes = [...new Set(allData.map(d => formatShortTime(d.time)))].sort();
    const series = Object.entries(grouped).map(([id, items], i) => {
        const valueMap = {};
        items.forEach(d => { valueMap[formatShortTime(d.time)] = d.value; });
        return {
            name: id,
            type: 'line',
            data: allTimes.map(t => valueMap[t] != null ? valueMap[t] : null),
            smooth: true,
            symbol: 'none',
            lineStyle: { width: 1.5, color: SERIES_COLORS[i % SERIES_COLORS.length] },
            connectNulls: true,
        };
    });

    const option = {
        ...getEchartsBaseOption(),
        xAxis: { ...getEchartsBaseOption().xAxis, data: allTimes },
        series,
    };

    safeRender(charts.compare, option);
}

function renderDistributionChart(metrics) {
    if (!metrics || !metrics.extremes) {
        safeRender(charts.distribution, { title: { text: '暂无数据', left: 'center', top: 'center', textStyle: { color: '#8ba3be' } } });
        return;
    }
    const e = metrics.extremes;
    const barData = [
        { name: '最大值', value: e.max },
        { name: '均值', value: e.mean },
        { name: '最小值', value: e.min },
    ];

    const option = {
        ...getEchartsBaseOption(),
        xAxis: { ...getEchartsBaseOption().xAxis, data: barData.map(d => d.name) },
        series: [{
            type: 'bar',
            data: barData.map((d, i) => ({
                ...d,
                itemStyle: { color: ['#ef4444', '#3b82f6', '#10b981'][i], borderRadius: [4, 4, 0, 0] },
            })),
            barWidth: '40%',
            label: { show: true, position: 'top', color: '#e8edf2', fontSize: 12, formatter: '{c}' },
        }],
    };

    safeRender(charts.distribution, option);
}

function renderVolatilityChart(data, metrics) {
    if (!data || data.length < 5) {
        safeRender(charts.volatility, { title: { text: '数据量不足', left: 'center', top: 'center', textStyle: { color: '#8ba3be' } } });
        return;
    }

    const windowSize = Math.max(5, Math.floor(data.length / 20));
    const volData = [];
    const times = [];

    for (let i = windowSize; i <= data.length; i++) {
        const slice = data.slice(i - windowSize, i).map(d => d.value);
        const mean = slice.reduce((a, b) => a + b, 0) / slice.length;
        const std = Math.sqrt(slice.reduce((a, b) => a + (b - mean) ** 2, 0) / slice.length);
        volData.push(+std.toFixed(4));
        times.push(formatShortTime(data[i - 1].time));
    }

    const option = {
        ...getEchartsBaseOption(),
        xAxis: { ...getEchartsBaseOption().xAxis, data: times },
        series: [{
            name: '滚动标准差',
            type: 'line',
            data: volData,
            smooth: true,
            symbol: 'none',
            lineStyle: { width: 2, color: '#f59e0b' },
            areaStyle: {
                color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
                    { offset: 0, color: 'rgba(245,158,11,0.25)' },
                    { offset: 1, color: 'rgba(245,158,11,0.02)' },
                ]),
            },
        }],
    };

    safeRender(charts.volatility, option);
}

function renderSteadyChart(data, metrics) {
    if (!data || data.length < 2 || !metrics || !metrics.steady_state) {
        safeRender(charts.steady, { title: { text: '数据量不足', left: 'center', top: 'center', textStyle: { color: '#8ba3be' } } });
        return;
    }

    const times = data.map(d => formatShortTime(d.time));
    const values = data.map(d => d.value);
    const mean = metrics.extremes != null ? metrics.extremes.mean : values.reduce((a, b) => a + b, 0) / values.length;
    const threshold = (parseFloat($('#steadyThreshold').value) || 5) / 100;

    const upperLine = new Array(values.length).fill(+(mean * (1 + threshold)).toFixed(4));
    const lowerLine = new Array(values.length).fill(+(mean * (1 - threshold)).toFixed(4));
    const meanLine = new Array(values.length).fill(+mean.toFixed(4));

    const option = {
        ...getEchartsBaseOption(),
        xAxis: { ...getEchartsBaseOption().xAxis, data: times },
        series: [
            {
                name: '传感器值',
                type: 'line',
                data: values,
                smooth: true,
                symbol: 'none',
                lineStyle: { width: 2, color: '#3b82f6' },
            },
            {
                name: '均值',
                type: 'line',
                data: meanLine,
                lineStyle: { width: 1, color: '#10b981', type: 'dashed' },
                symbol: 'none',
            },
            {
                name: '上界',
                type: 'line',
                data: upperLine,
                lineStyle: { width: 1, color: '#ef4444', type: 'dotted' },
                symbol: 'none',
            },
            {
                name: '下界',
                type: 'line',
                data: lowerLine,
                lineStyle: { width: 1, color: '#ef4444', type: 'dotted' },
                symbol: 'none',
                areaStyle: {
                    color: 'rgba(16,185,129,0.08)',
                },
            },
        ],
    };

    if (metrics.steady_state.steady_segments && metrics.steady_state.steady_segments.length > 0) {
        option.series[3].markArea = {
            silent: true,
            data: metrics.steady_state.steady_segments.map(seg => [
                { xAxis: formatShortTime(seg.start) },
                { xAxis: formatShortTime(seg.end) },
            ]),
            itemStyle: { color: 'rgba(16,185,129,0.12)' },
        };
    }

    safeRender(charts.steady, option);
}

function updateStats(metrics) {
    if (!metrics) {
        ['#statMax', '#statMin', '#statMean', '#statVolatility', '#statCV', '#statSteady', '#statAnomaly'].forEach(id => {
            $(id).textContent = '--';
        });
        return;
    }
    const e = metrics.extremes || {};
    const v = metrics.volatility || {};
    const s = metrics.steady_state || {};

    $('#statMax').textContent = e.max != null ? e.max.toFixed(3) : '--';
    $('#statMin').textContent = e.min != null ? e.min.toFixed(3) : '--';
    $('#statMean').textContent = e.mean != null ? e.mean.toFixed(3) : '--';
    $('#statVolatility').textContent = v.volatility != null ? v.volatility.toFixed(4) : '--';
    $('#statCV').textContent = v.cv != null ? (v.cv * 100).toFixed(2) + '%' : '--';
    $('#statSteady').textContent = formatDuration(s.steady_duration_seconds);
}

async function loadSensors() {
    try {
        const res = await apiGet(`/dashboard/sensors?start=${currentTimeRange}`);
        const list = res.sensors || [];
        const select = $('#sensorSelect');
        select.innerHTML = '<option value="">请选择传感器</option>';
        list.forEach(s => {
            const opt = document.createElement('option');
            opt.value = s.sensor_id;
            opt.textContent = `${s.sensor_id} (${TYPE_LABELS[s.sensor_type] || s.sensor_type})`;
            select.appendChild(opt);
        });

        const listEl = $('#sensorList');
        listEl.innerHTML = '';
        if (list.length === 0) {
            listEl.innerHTML = '<div style="color:var(--text-secondary);font-size:13px;padding:8px;">暂无传感器数据</div>';
        }
        list.forEach(s => {
            const item = document.createElement('div');
            item.className = 'sensor-item' + (s.sensor_id === currentSensorId ? ' active' : '');
            item.innerHTML = `<span>${s.sensor_id}</span><span class="sensor-type-badge ${s.sensor_type}">${TYPE_LABELS[s.sensor_type] || s.sensor_type}</span>`;
            item.addEventListener('click', () => {
                currentSensorId = s.sensor_id;
                currentSensorType = s.sensor_type;
                select.value = s.sensor_id;
                $('#sensorTypeSelect').value = s.sensor_type;
                loadSensorData();
            });
            listEl.appendChild(item);
        });

        setConnectionStatus('ok');
    } catch (e) {
        setConnectionStatus('error');
        console.error('加载传感器列表失败:', e);
    }
}

async function loadSensorData() {
    if (!currentSensorId) return;

    if (loadDataAbortController) {
        loadDataAbortController.abort();
    }
    loadDataAbortController = new AbortController();
    const signal = loadDataAbortController.signal;

    const typeFilter = $('#sensorTypeSelect').value;
    currentTimeRange = $('#timeRange').value;

    updateStats(null);
    Object.values(charts).forEach(c => {
        if (c) c.clear();
    });

    try {
        const enableAnomaly = $('#enableAnomaly').checked;
        const anomalyMethod = $('#anomalyMethod').value;

        const requests = [
            apiGet(`/dashboard/series?sensor_id=${currentSensorId}${typeFilter ? '&sensor_type=' + typeFilter : ''}&start=${currentTimeRange}`, signal),
            apiGet(`/dashboard/metrics?sensor_id=${currentSensorId}${typeFilter ? '&sensor_type=' + typeFilter : ''}&start=${currentTimeRange}&steady_threshold=${(parseFloat($('#steadyThreshold').value) || 5) / 100}`, signal),
            apiGet(`/dashboard/overview?start=${currentTimeRange}`, signal),
        ];

        if (enableAnomaly) {
            requests.push(
                apiGet(`/anomaly/series-marked?sensor_id=${currentSensorId}${typeFilter ? '&sensor_type=' + typeFilter : ''}&start=${currentTimeRange}&method=${anomalyMethod}`, signal)
            );
        }

        const results = await Promise.all(requests);
        if (signal.aborted) return;

        const seriesRes = results[0];
        const metricsRes = results[1];
        const overviewRes = results[2];
        const anomalyRes = enableAnomaly ? results[3] : null;

        const data = seriesRes.data || [];
        currentMetrics = metricsRes.metrics;
        currentSensorType = typeFilter || (data.length > 0 ? data[0].sensor_type : '');

        let anomalyIndices = [];
        if (anomalyRes && anomalyRes.anomaly_summary) {
            anomalyIndices = anomalyRes.anomaly_summary.anomalies.map(a => a.index);
            $('#statAnomaly').textContent = anomalyRes.anomaly_summary.anomaly_count || 0;
        } else {
            $('#statAnomaly').textContent = '--';
        }

        renderTimeSeriesChart(data, anomalyIndices);
        updateStats(currentMetrics);
        renderDistributionChart(currentMetrics);
        renderVolatilityChart(data, currentMetrics);
        renderSteadyChart(data, currentMetrics);
        renderCompareChart(overviewRes.data || []);

        setConnectionStatus('ok');
    } catch (e) {
        if (e.name !== 'AbortError') {
            setConnectionStatus('error');
            console.error('加载数据失败:', e);
        }
    } finally {
        if (loadDataAbortController && !signal.aborted) {
            loadDataAbortController = null;
        }
    }
}

async function handleDrilldown(params) {
    if (!currentSensorId) return;

    const chart = charts.timeSeries;
    const option = chart.getOption();
    if (!option || !option.dataZoom || option.dataZoom.length === 0) return;

    const dz = option.dataZoom[0];
    const xData = option.xAxis && option.xAxis[0] ? option.xAxis[0].data : [];
    const total = xData.length;
    if (total === 0) return;

    const startIdx = Math.floor(dz.start / 100 * total);
    const endIdx = Math.ceil(dz.end / 100 * total) - 1;

    if (endIdx - startIdx < 5) return;

    const panel = $('#drilldownPanel');
    panel.style.display = 'block';

    if (!xData[startIdx] || !xData[endIdx]) return;

    const typeFilter = $('#sensorTypeSelect').value;
    try {
        const res = await apiGet(`/dashboard/series?sensor_id=${currentSensorId}${typeFilter ? '&sensor_type=' + typeFilter : ''}&start=${currentTimeRange}`);
        const allData = res.data || [];
        const sliceData = allData.slice(startIdx, endIdx + 1);
        const times = sliceData.map(d => formatShortTime(d.time));
        const values = sliceData.map(d => d.value);

        charts.drilldown = charts.drilldown || echarts.init($('#drilldownChart'));

        const drillOption = {
            ...getEchartsBaseOption(),
            xAxis: { ...getEchartsBaseOption().xAxis, data: times },
            series: [{
                type: 'line',
                data: values,
                smooth: true,
                symbol: 'circle',
                symbolSize: 4,
                lineStyle: { width: 2, color: '#3b82f6' },
            }],
        };
        charts.drilldown.clear();
        charts.drilldown.setOption(drillOption, true, false);
        charts.drilldown.resize();

        const tableWrap = $('#drilldownTable');
        if (sliceData.length > 0) {
            let html = '<table><thead><tr><th>时间</th><th>传感器ID</th><th>类型</th><th>数值</th><th>单位</th></tr></thead><tbody>';
            sliceData.forEach(d => {
                html += `<tr><td>${formatTime(d.time)}</td><td>${d.sensor_id}</td><td>${TYPE_LABELS[d.sensor_type] || d.sensor_type}</td><td>${d.value}</td><td>${d.unit}</td></tr>`;
            });
            html += '</tbody></table>';
            tableWrap.innerHTML = html;
        }
    } catch (e) {
        console.error('下钻数据加载失败:', e);
    }
}

function exportFile(format) {
    if (!currentSensorId) { alert('请先选择传感器'); return; }
    const typeFilter = $('#sensorTypeSelect').value;
    const url = format === 'csv'
        ? `/api/dashboard/export?sensor_id=${currentSensorId}&start=${currentTimeRange}${typeFilter ? '&sensor_type=' + typeFilter : ''}`
        : `/api/dashboard/export/excel?sensor_id=${currentSensorId}&start=${currentTimeRange}${typeFilter ? '&sensor_type=' + typeFilter : ''}`;
    window.open(url, '_blank');
}

async function loadArchiveStats() {
    try {
        const stats = await apiGet('/archive/stats');
        const statsHtml = `
            <div>总文件数: <b>${stats.total_files || 0}</b></div>
            <div>总大小: <b>${stats.total_size_mb || 0}</b> MB</div>
        `;
        $('#archiveStats').innerHTML = statsHtml;

        const list = await apiGet('/archive/list?period=daily');
        const files = list.daily || [];
        if (files.length === 0) {
            $('#archiveList').innerHTML = '<div style="color:var(--text-secondary);">暂无归档文件</div>';
        } else {
            let html = '<table><thead><tr><th>文件名</th><th>大小</th><th>操作</th></tr></thead><tbody>';
            files.forEach(f => {
                html += `<tr>
                    <td>${f.filename}</td>
                    <td>${(f.size_bytes / 1024).toFixed(1)} KB</td>
                    <td><a href="/api/archive/download?filepath=${encodeURIComponent(f.path)}" target="_blank">下载</a></td>
                </tr>`;
            });
            html += '</tbody></table>';
            $('#archiveList').innerHTML = html;
        }
    } catch (e) {
        $('#archiveStats').textContent = '加载失败';
    }
}

function init() {
    initCharts();
    loadSensors();

    $('#queryBtn').addEventListener('click', () => {
        currentSensorId = $('#sensorSelect').value;
        currentSensorType = $('#sensorTypeSelect').value;
        if (!currentSensorId) { alert('请选择传感器'); return; }
        loadSensorData();
    });

    $('#refreshBtn').addEventListener('click', loadSensors);

    $('#sensorSelect').addEventListener('change', (e) => {
        currentSensorId = e.target.value;
        if (currentSensorId) loadSensorData();
    });

    $('#closeDrilldown').addEventListener('click', () => {
        $('#drilldownPanel').style.display = 'none';
    });

    $('#exportCSV').addEventListener('click', () => exportFile('csv'));
    $('#exportExcel').addEventListener('click', () => exportFile('excel'));

    $('#openArchiveBtn').addEventListener('click', () => {
        $('#archivePanel').style.display = 'block';
        loadArchiveStats();
    });

    $('#closeArchive').addEventListener('click', () => {
        $('#archivePanel').style.display = 'none';
    });

    $('#executeArchive').addEventListener('click', async () => {
        const period = $('#archivePeriod').value;
        const deleteAfter = $('#archiveDelete').checked;
        const btn = $('#executeArchive');
        btn.disabled = true;
        btn.textContent = '执行中...';
        try {
            const res = await apiGet(`/archive/execute?period=${period}&archive_to=file&delete_after=${deleteAfter}`);
            alert(`归档完成！处理了 ${res.record_count || 0} 条记录`);
            loadArchiveStats();
        } catch (e) {
            alert('归档失败: ' + e.message);
        } finally {
            btn.disabled = false;
            btn.textContent = '执行归档';
        }
    });
}

document.addEventListener('DOMContentLoaded', init);
