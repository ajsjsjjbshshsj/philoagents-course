import {
  createElement,
  LayoutDashboard,
  UsersRound,
  Landmark,
  Repeat2,
  Activity,
  Wallet,
  ChevronRight,
  Info,
  ArrowUpRight,
  ArrowDownRight,
  Users,
  MessagesSquare,
  Clock3,
  Image,
  Layers3,
  RotateCcw,
  ScanLine,
  TriangleAlert,
} from "lucide";
import {
  gold,
  green,
  blue,
  purple,
  red,
  graph,
  spark,
  bubbles,
  heat,
  noData,
} from "./charts";
export const icon = (i) => createElement(i).outerHTML;
export const pages = {
  overview: ["数据总览", LayoutDashboard],
  behavior: ["玩家行为", UsersRound],
  cast: ["哲学家排行", Landmark],
  retention: ["留存与传播", Repeat2],
  performance: ["性能监控", Activity],
  budget: ["成本预算", Wallet],
};
const money = (v) => (v == null ? "—" : "¥" + v.toFixed(2)),
  pct = (v) => (v == null ? "—" : v + "%"),
  num = (v) => v ?? "—";
const tags = (txt) => `<span class="note">${txt}</span>`;
const link = (page, label = "查看详情") =>
  `<a href="#${page}" class="more">${label} ${icon(ChevronRight)}</a>`;
const box = (title, body, extra = "", cl = "") =>
  `<article class="panel ${cl}"><div class="bar"><h2>${title}</h2>${extra}</div>${body}</article>`;
const grid = (body, cl = "") => `<section class="grid ${cl}">${body}</section>`;
const desc = (t) => `<p class="desc">${t}</p>`;
const table = (headers, rows) =>
  `<div class="scroll"><table><thead><tr>${headers.map((h) => "<th>" + h + "</th>").join("")}</tr></thead><tbody>${rows.map((row) => "<tr>" + row.map((v) => "<td>" + num(v) + "</td>").join("") + "</tr>").join("")}</tbody></table></div>`;
const chip = (label, value, sub = "") =>
  `<article class="stat"><span>${label}</span><strong>${num(value)}</strong><small>${sub}</small></article>`;
const metrics = (...list) =>
  grid(list.map((p) => chip(...p)).join(""), "metrics");
const img = (r) => `<img class="portrait" src="${r.avatar}" alt="">`;
const change = (v, unit = "") =>
  v == null
    ? "—"
    : `<span class="${v > 0 ? "positive" : v < 0 ? "negative" : ""}">${v ? icon(v > 0 ? ArrowUpRight : ArrowDownRight) : ""}${Math.abs(v)}${unit}</span>`;
const kpiStyle = {
  today_players: [Users, gold],
  ten_turns_pct: [MessagesSquare, green],
  next_day_pct: [RotateCcw, blue],
  card_pct: [Layers3, purple],
  active_5m: [Clock3, green],
  replied: [MessagesSquare, blue],
  three_turns_pct: [ScanLine, gold],
  budget_today: [Wallet, purple],
};
function kpi(k) {
  const [symbol, color] = kpiStyle[k.key],
    rate = k.unit === "%",
    v = k.value;
  const delta = k.delta.value;
  const unit = rate ? " 个百分点" : k.unit;
  const data =
    v == null
      ? k.key === "next_day_pct" && k.compare_note.includes("尚未")
        ? "待观察"
        : "暂无数据"
      : k.unit === "元"
        ? money(v)
        : v.toLocaleString("zh-CN") + (rate ? "<em>%</em>" : "");
  return `<article class="stat" style="--ink:${color}"><div class="label">${icon(symbol)}${k.label}<button class="info" aria-label="${k.tooltip}" data-tip="${k.tooltip}">${icon(Info)}</button></div>
 <div class="number"><strong>${data}</strong>${spark(k.sparkline, color)}</div>
 <small>${delta != null ? change(delta, unit) + " " + (k.key === "today_players" ? "较昨日同期" : "较上期") : k.compare_note}</small></article>`;
}
function funnel(steps) {
  return (
    '<div class="stages">' +
    steps
      .map(
        (s, i) =>
          `<div class="stage"><span>${s.label.replace("完成第 ", "").replace(" 轮", " 轮对话")}</span><div class="rail"><div style="width:${s.pct_of_enter || 0}%;opacity:${1 - i * 0.085}"></div></div><b>${s.players}</b><span>${pct(s.pct_of_enter)}</span></div>`,
      )
      .join("") +
    "</div>"
  );
}
function leaders(rows) {
  return rows
    .slice(0, 5)
    .map(
      (r, i) =>
        `<a class="rank" href="#cast/${r.id}"><i>${String(i + 1).padStart(2, "0")}</i>${img(r)}<b>${r.zh}</b><div class="rail"><div style="width:${(100 * r.replied_players) / (rows[0].replied_players || 1)}%"></div></div><span>${r.replied_players} 人</span></a>`,
    )
    .join("");
}
function budgetBar(b) {
  const t = b.today;
  if (!t.has_record)
    return desc(
      b.error ? "账本暂不可用，其他统计可正常查看。" : "今日暂无账本记录。",
    );
  const c = {
    normal: green,
    caution: gold,
    warning: "#ee934f",
    exhausted: red,
  }[t.status];
  return `<div class="budget" style="--ink:${c}"><div><b>${money(t.used_cny)}</b> / ${money(b.daily_limit_cny)}<span>${pct(t.used_pct)}</span></div><div class="rail"><div style="width:${Math.min(100, t.used_pct)}%"></div></div><div>${t.used_pct >= 100 ? "预算已达上限" : "剩余 " + money(t.remaining_cny)}<small> 北京时间 00:00 重置</small></div></div>`;
}
function overview({ overview: o, behavior: b }) {
  const cards = Object.fromEntries(o.kpis.map((k) => [k.key, kpi(k)]));
  const today = o.range.includes_today;
  return (
    grid(
      ["today_players", "ten_turns_pct", "next_day_pct", "card_pct"]
        .map((k) => cards[k])
        .join(""),
      "metrics primary",
    ) +
    grid(
      box(
        "玩家参与趋势",
        graph(
          o.daily,
          [
            ["参与玩家", (d) => d.players],
            ["完成首轮", (d) => d.unique.replied, blue],
            ["聊满十轮", (d) => d.unique.ten_turns, green],
          ],
          "人",
          248,
        ),
        tags(today ? "含今日未完数据" : "每日去重"),
      ) + box("对话漏斗", funnel(o.funnel), link("behavior", "严格顺序")),
      "split",
    ) +
    grid(
      box(
        "哲学家人气榜",
        leaders(o.top_philosophers),
        link("cast", "全部 12 位"),
      ) +
        box(
          "十轮对话转化率",
          graph(
            o.daily,
            [["十轮率", (d) => d.pct_of_players.ten_turns, green]],
            "%",
            233,
          ),
          tags("占参与玩家"),
        ),
    ) +
    grid(
      ["active_5m", "replied", "three_turns_pct", "budget_today"]
        .map((k) => cards[k])
        .join(""),
      "metrics",
    ) +
    grid(
      box(
        "首字延迟 · P95",
        graph(o.latency_trend, [["P95", (d) => d.p95_ms, blue]], " ms", 155),
        link("performance"),
      ) +
        box(
          "今日模型预算",
          budgetBar(o.budget) + desc("含预占金额，按游戏账本估算。"),
          link("budget"),
        ),
    )
  );
}
function behavior({ behavior: b }) {
  const t = b.turn_stats,
    steps = b.funnel.strict;
  return (
    metrics(
      ["平均对话轮数", t.avg_turns, b.session_samples + " 段有回复的对话"],
      ["对话轮数中位数", t.median_turns, "按角色与访问分段"],
      [
        "仅聊一轮",
        pct(t.one_turn_only_pct),
        t.one_turn_only_players + " / " + t.replied_players + " 名对话玩家",
      ],
      [
        "对话两位及以上",
        pct(t.two_speakers_pct),
        t.two_speakers_players + " / " + b.sample_size + " 名参与者",
      ],
    ) +
    grid(
      box("对话漏斗", funnel(steps), tags("严格顺序")) +
        box(
          "对话轮数分布",
          graph(
            t.distribution,
            [["对话数", (r) => r.count, blue]],
            " 段",
            240,
            true,
          ),
          tags(b.session_samples + " 段"),
        ),
    ) +
    box(
      "各阶段转化",
      table(
        ["阶段", "顺序到达", "占参与者", "上一步转化", "流失人数", "独立统计"],
        steps.map((s, i) => [
          s.label,
          s.players,
          pct(s.pct_of_enter),
          i ? pct(s.step_conversion_pct) : "—",
          i ? s.drop_off : "—",
          b.funnel.canonical[i].players,
        ]),
      ) +
        desc(
          b.funnel.note +
            " 严格顺序要求同一次访问先进入、再打开该角色、再收到回复。独立统计允许中间事件缺失。",
        ),
    ) +
    box(
      "设备转化对比",
      table(
        ["设备", "参与人数", "首轮", "三轮", "十轮"],
        b.device_compare.map((d) => [
          d.device === "touch" ? "触控" : "桌面",
          d.players,
          pct(d.replied_pct),
          pct(d.three_turns_pct),
          pct(d.ten_turns_pct),
        ]),
      ) + desc("按操作方式分类，跨设备玩家可重复出现。"),
    ) +
    box("活跃时段", heat(b.hourly_heatmap, true), tags("每小时事件数"))
  );
}
let sort = "replied_players",
  order = -1;
export function setSort(key) {
  order = sort === key ? -order : -1;
  sort = key;
}
function cast({ cast: c }, id) {
  const rows = [...c.philosophers].sort((a, b) =>
    a[sort] == null
      ? b[sort] == null
        ? 0
        : 1
      : b[sort] == null
        ? -1
        : (a[sort] - b[sort]) * order,
  );
  const selected = rows.find((r) => r.id === id) || c.philosophers[0];
  const cols = {
    opened_players: "打开",
    replied_players: "对话",
    total_replies: "总轮数",
    avg_turns_per_session: "平均轮数",
    three_turn_pct: "三轮人数 / 率",
    ten_turn_pct: "十轮人数 / 率",
    first_chunk_p50_ms: "首字 P50",
    failure_rate_pct: "失败占比",
  };
  const heads = Object.entries(cols).map(
    ([k, n]) =>
      `<button data-sort="${k}">${n} ${sort === k ? (order < 0 ? "↓" : "↑") : "↕"}</button>`,
  );
  return (
    grid(
      box(
        "人气与对话深度",
        bubbles(rows, (id) => (location.hash = "cast/" + id)),
        tags("气泡大小代表总轮数"),
      ) +
        box(
          img(selected) + selected.zh,
          graph(
            selected.trend,
            [
              ["对话人数", (d) => d.players],
              ["回复轮数", (d) => d.replies, blue],
            ],
            "",
            255,
          ),
          tags("点击气泡或角色切换"),
        ),
    ) +
    box(
      "角色明细",
      table(
        ["哲学家", ...heads, "对话人数变化", "十轮率变化"],
        rows.map((r) => [
          `<a class="role ${selected.id === r.id ? "chosen" : ""}" href="#cast/${r.id}">${img(r)}${r.zh}${r.low_sample ? "<small>样本少</small>" : ""}</a>`,
          r.opened_players,
          r.replied_players,
          r.total_replies,
          r.avg_turns_per_session,
          r.three_turn_players + " / " + pct(r.three_turn_pct),
          r.ten_turn_players + " / " + pct(r.ten_turn_pct),
          r.first_chunk_samples
            ? r.first_chunk_p50_ms + " ms · " + r.first_chunk_samples + " 次"
            : "—",
          pct(r.failure_rate_pct),
          change(r.delta_replied_players.value),
          change(r.delta_ten_turn_pct.value, " pp"),
        ]),
      ) +
        desc(
          "三轮和十轮的分母为与该角色完成对话的玩家数。少于 10 人标记样本少。失败占比按失败事件数除以回复和失败事件总数。变化对比上一等长周期，pp 表示百分点。",
        ) +
        desc(
          "首字为每次回复的首个可见文本片段。现有分享事件无法归属到具体角色。",
        ),
      tags("可点击列标题排序"),
    )
  );
}

function retention({ retention: { retention: r, sharing: s } }) {
  const rates = [r.d1, r.d3, r.d7];
  const habit = rates.map((d, i) => [
    "D" + [1, 3, 7][i] + " 回访率",
    d.series.some((x) => x.observable) ? pct(d.pct) : "待观察",
    d.returned + " / " + d.base + " 可观察人次",
  ]);
  return (
    metrics(...habit, [
      "石板生成率",
      pct(s.card_rate_pct),
      s.card_players + " / " + s.players + " 人",
    ]) +
    grid(
      box(
        "每日回访率",
        graph(
          r.d1.series,
          [
            ["D1", (d) => d.pct],
            ["D3", (_, i) => r.d3.series[i].pct, blue],
            ["D7", (_, i) => r.d7.series[i].pct, green],
          ],
          "%",
        ),
        tags("仅含完整观察日"),
      ) +
        box(
          "石板传播趋势",
          graph(
            s.daily,
            [
              ["生成", (d) => d.card],
              ["保存", (d) => d.save_click, blue],
              ["分享", (d) => d.share_click, green],
              ["返回", (d) => d.share_resolved, purple],
            ],
            "人",
          ),
          tags("按日去重"),
        ),
    ) +
    box(
      "传播行为",
      table(
        ["生成石板", "点击保存", "点击分享", "系统返回"],
        [
          [
            s.card_players + " 人",
            s.save_click_players + " 人",
            s.share_click_players + " 人",
            s.share_resolved_players + " 人",
          ],
          [
            "后续转化",
            pct(s.save_from_card_pct) + " 生成后保存",
            pct(s.share_from_card_pct) + " 生成后分享",
            pct(s.share_resolve_rate_pct) + " 点击后返回",
          ],
        ],
      ) + desc("后续转化按同一玩家的事件顺序计算。" + s.note),
    ) +
    box(
      "首次观测分组留存",
      table(
        [
          "首次观测",
          "人数",
          ...Array.from({ length: 7 }, (_, i) => "D" + (i + 1)),
        ],
        r.cohorts.map((row) => [
          row.cohort_day,
          row.size,
          ...row.cells
            .slice(1)
            .map((c) =>
              c.observable
                ? `<span class="cell" style="background:rgba(223,185,120,${Math.min(0.75, (c.pct || 0) * 0.012)})">${pct(c.pct)}</span>`
                : "待观察",
            ),
        ]),
      ) +
        desc(
          "按近 30 天内首次观测到的进入日期分组。回访率使用每日参与者为基数，未结束的日期不计入分母。",
        ),
    ) +
    box(
      "每日参与者回访热力图",
      heat(r.revisit_heatmap),
      tags("纵轴为参与日 · 横轴为回访日"),
    )
  );
}
function performanceView({ performance: p }) {
  const l = p.latency,
    f = p.fps,
    t = f.touch;
  return (
    metrics(
      ...[50, 90, 95, 99].map((n) => [
        "首字 P" + n,
        l.samples ? l["p" + n + "_ms"] + " ms" : "—",
        l.samples + " 个样本" + (l.low_sample ? " · 样本少" : ""),
      ]),
    ) +
    grid(
      box(
        "首字延迟趋势",
        graph(
          l.daily,
          [
            ["P50", (d) => d.p50_ms],
            ["P95", (d) => d.p95_ms, blue],
          ],
          " ms",
        ),
        tags("毫秒"),
      ) + box("首字延迟分布", hist(l.histogram, "次"), tags("毫秒")),
    ) +
    metrics(
      [
        "失败玩家占比",
        pct(p.failure.failed_players_pct),
        p.failure.failed_players + " / " + p.failure.players + " 人",
      ],
      ["触控平均 FPS", t.avg, t.samples + " 个样本"],
      ["触控 FPS 中位数", t.median, t.samples + " 个样本"],
      [
        "触控 ≥ 30 FPS",
        pct(t.ge_30fps_pct),
        t.low_sample ? "样本少" : t.samples + " 个样本",
      ],
    ) +
    grid(
      box(
        "帧率分布",
        graph(
          f.touch_distribution,
          [
            ["触控", (r) => r.count],
            ["桌面", (_, i) => f.desktop_distribution[i].count, blue],
          ],
          " 次",
          215,
          true,
        ),
      ) +
        box(
          "设备表现",
          table(
            ["设备", "首字 P95", "平均 FPS", "≥30 FPS"],
            ["touch", "desktop"].map((k, i) => [
              i ? "桌面" : "触控",
              num(l.by_device[k].p95_ms) +
                " · " +
                l.by_device[k].samples +
                " 次",
              num(f[k].avg) + " · " + f[k].samples + " 次",
              pct(f[k].ge_30fps_pct),
            ]),
          ) +
            desc(
              p.latency_note +
                " 本期有 " +
                l.replies_without_first_ms +
                " 轮无首字样本。",
            ) +
            desc("FPS 来自前台连续漫游 5 秒的首次采样，触控与桌面分别统计。"),
        ),
    )
  );
}
function hist(rows, unit) {
  return rows.some((r) => r.count)
    ? graph(
        rows.map((r) => ({ ...r, label: r.label.replace("ms", "") })),
        [["样本数", (r) => r.count, blue]],
        " " + unit,
        215,
        true,
      )
    : noData;
}
function budget(data) {
  const b = data.budget || data.overview.budget;
  return (
    box("今日模型调用预算", budgetBar(b), tags(b.as_of_day)) +
    metrics(
      [
        "近 7 天日均",
        money(b.avg_daily_7d_cny),
        b.recorded_days_7d + " 个记录日",
      ],
      [
        "近 30 天日均",
        money(b.avg_daily_30d_cny),
        b.recorded_days_30d + " 个记录日",
      ],
      ["月消耗估算", money(b.estimated_monthly_cny), "近 7 天日均 × 30"],
      ["每日上限", money(b.daily_limit_cny), "北京时间零点重置"],
    ) +
    grid(
      box(
        "近 7 天用量",
        graph(b.trend_7d, [["用量", (r) => r.used_cny]], " 元", 220, true),
        tags("人民币"),
      ) +
        box(
          "近 30 天用量",
          graph(b.trend_30d, [["用量", (r) => r.used_cny, green]], " 元"),
          tags("人民币"),
        ),
    ) +
    box(
      "预算说明",
      desc(
        "按有账本记录的日期计算日均。金额包含尚未结算的预占，覆盖所有受管调用，可能与云厂商最终账单有差异。",
      ) + desc("玩家数据仅覆盖自愿参与者，因此这里不计算人均成本。"),
    )
  );
}
export function render(page, data, id) {
  if (data.unavailable && page !== "budget")
    return box(
      "统计数据暂不可用",
      desc("读取失败或事件量超出上限，请稍后刷新。仍可尝试查看成本预算。"),
      link("budget"),
    );
  return (
    (data.overview?.event_count === 0 && page !== "budget"
      ? desc("所选日期暂无参与数据。")
      : "") +
    {
      overview,
      behavior,
      cast,
      retention,
      performance: performanceView,
      budget,
    }[page](data, id)
  );
}
