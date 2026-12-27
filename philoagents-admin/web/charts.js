import * as ec from "echarts/core";
import {
  LineChart,
  BarChart,
  ScatterChart,
  HeatmapChart,
} from "echarts/charts";
import {
  GridComponent,
  TooltipComponent,
  LegendComponent,
  VisualMapComponent,
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
ec.use([
  LineChart,
  BarChart,
  ScatterChart,
  HeatmapChart,
  GridComponent,
  TooltipComponent,
  LegendComponent,
  VisualMapComponent,
  CanvasRenderer,
]);
export const gold = "#dfb978",
  green = "#63c4aa",
  blue = "#82a6ed",
  purple = "#b598df",
  red = "#df7d75";
const palette = [gold, green, blue, purple, red];
const configs = [],
  mounted = [];
const common = {
  animation: false,
  color: palette,
  textStyle: {
    fontFamily: "Arial, Microsoft YaHei, sans-serif",
    color: "#a7adba",
  },
  tooltip: {
    trigger: "axis",
    confine: true,
    renderMode: "richText",
    backgroundColor: "#252730",
    textStyle: { color: "#efede7", fontSize: 12 },
    borderWidth: 0,
  },
  grid: { top: 16, bottom: 26, left: 43, right: 20 },
  xAxis: {
    type: "category",
    axisTick: { show: false },
    axisLine: { show: false },
    axisLabel: { color: "#999eaa", hideOverlap: true },
  },
  yAxis: {
    type: "value",
    splitNumber: 4,
    splitLine: { lineStyle: { color: "#303139", type: "dashed" } },
    axisLabel: { color: "#999eaa" },
  },
};
function chart(option, h = 220, click = null) {
  const n = configs.push([option, click]) - 1;
  return `<div class="chart" style="height:${h}px" data-chart="${n}"></div>`;
}
export function reset() {
  for (const [instance, observer] of mounted) {
    observer.disconnect();
    instance.dispose();
  }
  configs.length = mounted.length = 0;
}
export function draw() {
  document.querySelectorAll("[data-chart]").forEach((el) => {
    const [option, click] = configs[el.dataset.chart],
      instance = ec.init(el, null, {
        devicePixelRatio: Math.min(2, window.devicePixelRatio),
      });
    instance.setOption({ ...common, ...option });
    if (click) instance.on("click", click);
    const obs = new ResizeObserver(() => instance.resize());
    obs.observe(el);
    mounted.push([instance, obs]);
  });
}
export const noData = '<div class="empty">暂无数据</div>';
export function graph(rows, lines, unit = "", height = 215, bar = false) {
  if (!rows.length || !lines.some(([, fn]) => rows.some((r) => fn(r) != null)))
    return noData;
  const legend = lines.length > 1;
  return chart(
    {
      grid: {
        ...common.grid,
        top: legend ? 48 : 18,
        left: unit === "%" ? 48 : 45,
      },
      legend: {
        show: legend,
        top: 0,
        left: 0,
        icon: "circle",
        itemWidth: 8,
        itemHeight: 8,
        textStyle: { color: "#b9b9c1", fontSize: 11 },
      },
      xAxis: {
        ...common.xAxis,
        data: rows.map((r) => r.day?.slice(5).replace("-", "/") || r.label),
        boundaryGap: bar || rows.length === 1,
      },
      yAxis: {
        ...common.yAxis,
        minInterval: unit === "人" || unit === "轮" ? 1 : undefined,
        axisLabel: {
          ...common.yAxis.axisLabel,
          formatter: (v) => (unit === "%" ? v + "%" : v),
        },
      },
      series: lines.map(([name, fn, color], i) => ({
        name,
        type: bar ? "bar" : "line",
        smooth: 0.24,
        barMaxWidth: 32,
        symbol: "circle",
        showSymbol: rows.length < 15,
        symbolSize: 6,
        lineStyle: { width: 2.5 },
        itemStyle: { color: color || palette[i], borderRadius: [4, 4, 0, 0] },
        areaStyle:
          !bar && !i
            ? {
                color: new ec.graphic.LinearGradient(0, 0, 0, 1, [
                  { offset: 0, color: (color || gold) + "40" },
                  { offset: 1, color: (color || gold) + "02" },
                ]),
              }
            : undefined,
        data: rows.map(fn),
        tooltip: { valueFormatter: (v) => (v == null ? "暂无数据" : v + unit) },
      })),
    },
    height,
  );
}
export function bubbles(rows, click) {
  const data = rows.filter((r) => r.replied_players > 0);
  if (!data.length) return noData;
  return chart(
    {
      tooltip: {
        ...common.tooltip,
        trigger: "item",
        formatter: (p) =>
          p.name +
          "\n对话 " +
          p.value[0] +
          " 人 · 十轮 " +
          p.value[1] +
          "%\n总计 " +
          p.value[2] +
          " 轮",
      },
      grid: { ...common.grid, top: 30, right: 35, bottom: 40 },
      xAxis: {
        ...common.yAxis,
        minInterval: 1,
        name: "对话人数",
        nameLocation: "center",
        nameGap: 25,
      },
      yAxis: {
        ...common.yAxis,
        name: "十轮率",
        axisLabel: { formatter: "{value}%" },
      },
      series: [
        {
          type: "scatter",
          symbolSize: (v) => 12 + Math.min(36, Math.sqrt(v[2]) * 1.35),
          label: {
            show: true,
            position: "top",
            formatter: "{b}",
            color: "#d6d2c7",
            fontSize: 11,
          },
          labelLayout: { hideOverlap: true },
          data: data.map((r, i) => ({
            name: r.zh,
            value: [r.replied_players, r.ten_turn_pct, r.total_replies],
            itemStyle: { color: palette[i % 5], opacity: 0.8 },
          })),
        },
      ],
    },
    255,
    (p) => click(data[p.dataIndex].id),
  );
}
export function heat({ days, cells }, hours = false) {
  const valid = cells.filter((c) => c[2] != null);
  if (!valid.length || !valid.some((c) => c[2])) return noData;
  const labels = days.map((d) => d.slice(5));
  return chart(
    {
      grid: { top: 5, left: 45, right: 6, bottom: 28 },
      xAxis: {
        ...common.xAxis,
        data: hours ? Array.from({ length: 24 }, (_, i) => i + "时") : labels,
      },
      yAxis: { ...common.xAxis, data: labels, inverse: true },
      tooltip: {
        ...common.tooltip,
        trigger: "item",
        formatter: (p) =>
          labels[p.value[1]] +
          (hours
            ? " " + p.value[0] + " 时 · " + p.value[2] + " 次事件"
            : " → " + labels[p.value[0]] + " · " + p.value[2] + "%"),
      },
      visualMap: {
        min: 0,
        max: hours ? Math.max(...valid.map((c) => c[2])) : 100,
        show: false,
        inRange: { color: ["#25272e", "#63563e", "#ab8650", gold] },
      },
      series: [
        {
          type: "heatmap",
          data: valid,
          itemStyle: {
            borderColor: "#1b1c22",
            borderWidth: 2,
            borderRadius: 3,
          },
        },
      ],
    },
    Math.max(105, days.length * 21 + 34),
  );
}
export function spark(values, color) {
  const v = values.filter((x) => x != null);
  if (v.length < 2) return "";
  const min = Math.min(...v),
    range = Math.max(...v) - min || 1;
  const points = values
    .map((n, i) =>
      n == null
        ? ""
        : (i === 0 || values[i - 1] == null ? "M" : "L") +
          (1 + (82 * i) / (values.length - 1)) +
          "," +
          (28 - (24 * (n - min)) / range),
    )
    .join(" ");
  return `<svg class="spark" viewBox="0 0 84 32"><path d="${points}" stroke="${color}" stroke-width="1.8" stroke-linejoin="round" fill="none"/></svg>`;
}
