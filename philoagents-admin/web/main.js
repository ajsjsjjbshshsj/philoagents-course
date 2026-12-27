import "./style.css";
import { Menu, CalendarDays, RefreshCw, LockKeyhole } from "lucide";
import { pages, icon, render, setSort } from "./views";
import { draw, reset } from "./charts";
const $ = (s) => document.querySelector(s);
const el = $("#content"),
  from = $("#from"),
  to = $("#to"),
  days = $("#days");
const offset = (day, n) =>
  new Date(Date.parse(day) + 86400000 * n).toISOString().slice(0, 10);
let data,
  session,
  controller,
  idle,
  auto,
  busy = false;
let lastTouch = Date.now();
const nav = Object.entries(pages).map(
  ([key, [name, symbol]]) => `<a href="#${key}">${icon(symbol)}${name}</a>`,
);
$("nav").innerHTML =
  "<small>试玩分析</small>" +
  nav.slice(0, 4).join("") +
  "<small>系统运行</small>" +
  nav.slice(4).join("");
$("#menu").innerHTML = icon(Menu);
$("#shield").innerHTML = icon(LockKeyhole);
$("#refresh").innerHTML = icon(RefreshCw);
$("#calendar").innerHTML = icon(CalendarDays);
$("#etching").innerHTML =
  `<svg viewBox="0 0 230 165" fill="none" stroke="currentColor" stroke-width=".85"><path d="M0 135H230 M0 141H230 M0 150H230"/><circle cx="164" cy="54" r="35"/><circle cx="164" cy="54" r="39"/>
${Array.from({ length: 8 }, (_, i) => `<g transform="translate(${i * 33 - 14},0)"><path d="M0 135v-7h2V54H0v-6h13v6h-2v74h2v7m-13-7h13M0 54h13m-8 4v66m3-66v66M0 46a23 30 0 0 1 46 0H33a10 21 0 0 0-20 0Z"/></g>`).join("")}</svg>`;
const key = () =>
  Object.hasOwn(pages, location.hash.slice(1).split("/")[0])
    ? location.hash.slice(1).split("/")[0]
    : "overview";
function display() {
  const page = key();
  $("h1").textContent = pages[page][0];
  document.title = pages[page][0] + " · PhiloAgents Analytics";
  document
    .querySelectorAll("nav a")
    .forEach((a) => a.classList.toggle("selected", a.hash === "#" + page));
  $(".select").hidden = page === "budget";
  $("#dates").hidden = days.value !== "-1" || page === "budget";
  if (!data) return;
  reset();
  const o = data.overview;
  $("#sample").textContent =
    page === "budget"
      ? "游戏调用账本 · 固定滚动周期"
      : o
        ? o.range.start +
          " 至 " +
          o.range.end +
          "  ·  " +
          o.sample_size +
          " 名参与玩家"
        : "数据源异常";
  $("#clock").textContent =
    (o?.updated_at || data.updated_at).slice(11, 16) + " 更新";
  el.innerHTML = render(page, data, location.hash.split("/")[1]);
  draw();
}
function exit(msg) {
  controller?.abort();
  session = null;
  data = null;
  window.onhashchange = null;
  clearInterval(auto);
  clearTimeout(idle);
  reset();
  document.body.innerHTML = `<div class="empty">${msg}　<a href="/admin/login">重新登录</a></div>`;
}
async function api(path, method = "GET") {
  const res = await fetch("/admin/" + path, {
    method,
    cache: "no-store",
    signal: controller.signal,
    redirect: "error",
  });
  if ([401, 403].includes(res.status)) {
    exit("会话已结束");
    throw Error();
  }
  if (!res.ok)
    throw Error(
      res.status === 429 ? "请求较频繁，请稍后再试" : "暂时无法读取统计数据",
    );
  return res.status === 204 ? null : res.json();
}
function touch() {
  lastTouch = Date.now();
  if (!session) return;
  clearTimeout(idle);
  idle = setTimeout(() => exit("已锁定"), session.ttl * 1000);
}
async function load() {
  controller?.abort();
  const active = (controller = new AbortController());
  reset();
  data = null;
  busy = true;
  $("#refresh").disabled = true;
  $("#sample").textContent = "正在读取…";
  el.innerHTML = '<div class="loading"></div>';
  try {
    session = await api("api/session");
    if (!idle) touch();
    $("#mode").textContent = session.demo ? "本地模拟数据" : "私有统计";
    const today = session.today;
    for (const input of [from, to]) {
      input.min = offset(today, -29);
      input.max = today;
    }
    const period = Number(days.value);
    if (period !== -1) {
      to.value = period === 0 ? offset(today, -1) : today;
      from.value = offset(to.value, -Math.max(0, period - 1));
    }
    const result = await api(
      "api/report?start=" + from.value + "&end=" + to.value,
    );
    if (active.signal.aborted) return;
    data = result;
    display();
  } catch (err) {
    if (!active.signal.aborted) {
      console.error(err);
      $("#sample").textContent = "未能更新";
      el.innerHTML =
        '<div class="empty">读取失败，请检查连接或日期范围。<button id="retry">重试</button></div>';
      $("#retry").onclick = load;
    }
  } finally {
    if (!active.signal.aborted) {
      busy = false;
      $("#refresh").disabled = false;
    }
  }
}
days.onchange = () => {
  $("#dates").hidden = days.value !== "-1";
  if (days.value !== "-1") load();
};
$("#dates").onsubmit = (e) => {
  e.preventDefault();
  if (from.value <= to.value) load();
  else from.reportValidity();
};
from.oninput = () => {
  to.min = from.value;
};
$("#refresh").onclick = load;
$("#menu").onclick = () => document.body.classList.toggle("show");
$("#shade").onclick = () => document.body.classList.remove("show");
$("#person").onclick = () => $("#accountBox").toggleAttribute("hidden");
$("#logout").onclick = async () => {
  try {
    await api("logout", "POST");
    exit("已退出");
  } catch {
    if ($("#logout")) $("#logout").textContent = "重试退出";
  }
};
$("#auto").onchange = (e) => {
  clearInterval(auto);
  if (e.target.checked)
    auto = setInterval(() => {
      if (
        !document.hidden &&
        !busy &&
        Date.now() - lastTouch < session.ttl * 1000
      )
        load();
    }, 300000);
};
window.onhashchange = () => {
  document.body.classList.remove("show");
  display();
  window.scrollTo(0, 0);
};
document.addEventListener("click", (e) => {
  if (!e.target.closest(".account") && $("#accountBox"))
    $("#accountBox").hidden = true;
  const key = e.target.closest("[data-sort]")?.dataset.sort;
  if (key) {
    setSort(key);
    display();
  }
  if (e.target.closest("nav a")) document.body.classList.remove("show");
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    document.body.classList.remove("show");
    if ($("#accountBox")) $("#accountBox").hidden = true;
  }
});
for (const event of ["pointerdown", "keydown"])
  document.addEventListener(event, touch);
window.onpageshow = (e) => {
  if (e.persisted) location.reload();
};
document.addEventListener("visibilitychange", () => {
  if (
    !document.hidden &&
    session &&
    Date.now() - lastTouch > session.ttl * 1000
  )
    exit("已锁定");
});
display();
load();
