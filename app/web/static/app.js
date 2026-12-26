"use strict";
const tg = window.Telegram.WebApp;
const $ = (s) => document.querySelector(s);
const main = $("#main"), tabs = $("#tabs"), sheet = $("#sheet"), toastBox = $("#toast");

const MON = ["Январь", "Февраль", "Март", "Апрель", "Май", "Июнь", "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"];
const MON_GEN = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"];
const WD = ["вс", "пн", "вт", "ср", "чт", "пт", "сб"];
const WD_FULL = ["воскресенье", "понедельник", "вторник", "среда", "четверг", "пятница", "суббота"];
// Нитки месяцев: зимой холодные, к лету теплеют. Вторая строка для тёмной канвы.
const THREAD = {
  light: ["#2b69ad", "#5a55b5", "#17808c", "#3d8b42", "#c6407f", "#c01f38", "#cf5a1b", "#a87808", "#9a5a22", "#873726", "#5c6b7f", "#13755a"],
  dark: ["#74abea", "#a49ff2", "#54c1cd", "#83cf87", "#f58abb", "#ff6276", "#ff9a63", "#eec04e", "#dda26a", "#e08a76", "#a6b4c8", "#58c9a6"],
};

let S = null;                       // {today, entries, settings}
let byDay = new Map();
let tab = "today", pickDay = null, year = 0, month = null, query = "", favOnly = false, shown = 60, memory = null;

/* ---------- мелочи ---------- */
function el(tag, props = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else if (k === "class") n.className = v;
    else if (k === "style") n.style.cssText = v;
    else if (k in n && typeof v !== "string") n[k] = v;
    else n.setAttribute(k, v === true ? "" : v);
  }
  n.append(...solid(kids));
  return n;
}
const solid = (kids) => kids.flat(3).filter((x) => x != null && x !== false);
const show = (...kids) => main.replaceChildren(...solid(kids));
const D = (iso) => new Date(iso + "T12:00:00Z");
const iso = (d) => d.toISOString().slice(0, 10);
const shift = (day, n) => { const d = D(day); d.setUTCDate(d.getUTCDate() + n); return iso(d); };
const ymd = (day) => day.split("-").map(Number);
const human = (day) => { const [y, m, d] = ymd(day); return `${d} ${MON_GEN[m - 1]}` + (y === ymd(S.today)[0] ? "" : ` ${y}`); };
const near = (day) => day === S.today ? "сегодня" : day === shift(S.today, -1) ? "вчера" : human(day);
const plural = (n, a, b, c) => n % 10 === 1 && n % 100 !== 11 ? a : n % 10 > 1 && n % 10 < 5 && (n % 100 < 10 || n % 100 > 20) ? b : c;
const dark = () => document.documentElement.classList.contains("dark");
const thread = (m) => `--thread:${THREAD[dark() ? "dark" : "light"][m]}`;
const haptic = (kind) => { try { tg.HapticFeedback.notificationOccurred(kind); } catch { /* старый клиент */ } };

/* Стежок: короткая запись в одну нитку, обычная крестом, длинная двойным крестом */
function weight(day) {
  const list = byDay.get(day);
  if (!list) return 0;
  const n = list.reduce((s, e) => s + e.text.length, 0);
  return n < 60 ? 1 : n < 220 ? 2 : 3;
}
const STITCH = [
  '<circle cx="8" cy="8" r="1.3"/>',
  '<path d="M3 13L13 3"/>',
  '<path class="under" d="M3 3L13 13"/><path d="M3 13L13 3"/>',
  '<path class="under dbl" d="M8 1.5V14.5M1.5 8H14.5"/><path class="under" d="M3 3L13 13"/><path d="M3 13L13 3"/>',
];
function cross(w) {
  const t = document.createElement("template");
  t.innerHTML = `<svg class="cross" viewBox="0 0 16 16" aria-hidden="true">${STITCH[w]}</svg>`;
  return t.content.firstChild;
}

/* ---------- сервер ---------- */
async function api(method, path, body) {
  const stop = new AbortController(), timer = setTimeout(() => stop.abort(), 20000);
  let r, data;
  try {
    r = await fetch("/api" + path, {
      method, signal: stop.signal, body: body && JSON.stringify(body),
      headers: { "X-Init-Data": tg.initData, ...(body && { "Content-Type": "application/json" }) },
    });
    data = await r.json();
  } catch {
    throw new Error("Нет связи с сервером, попробуй ещё раз");
  } finally {
    clearTimeout(timer);
  }
  if (!r.ok) throw new Error(data.error || "Не получилось");
  return data;
}
function index() {
  S.entries.sort((a, b) => a.day === b.day ? a.id - b.id : a.day < b.day ? 1 : -1);
  byDay = new Map();
  for (const e of S.entries) byDay.has(e.day) ? byDay.get(e.day).push(e) : byDay.set(e.day, [e]);
}
async function load() {
  const old = S;
  S = await api("GET", "/state");
  index();
  if (!old || old.today !== S.today) { pickDay = S.today; year = ymd(S.today)[0]; }
}
/** Выполнить действие; ошибку показать словами. true, если получилось. */
async function act(fn) {
  try { await fn(); return true; } catch (e) { haptic("error"); toast(e.message); return false; }
}

let toastTimer;
function toast(text, label, fn) {
  clearTimeout(toastTimer);
  toastBox.replaceChildren(el("span", {}, text), ...(label ? [el("button", { onclick: () => { toastBox.hidden = true; fn(); } }, label)] : []));
  (sheet.open ? sheet : document.body).append(toastBox);  // поверх открытого окна
  toastBox.hidden = false;
  toastTimer = setTimeout(() => { toastBox.hidden = true; }, label ? 7000 : 3500);
}

/* ---------- запись ---------- */
function entryRow(e, { solo, when, mark, first = true } = {}) {
  const [, m, d] = ymd(e.day);
  return el("button", { class: "entry" + (solo ? " solo" : ""), style: thread(m - 1), "data-day": e.day, onclick: () => openEntry(e) },
    !solo && el("span", {}, first && el("span", { class: "num stitch" }, String(d)), first && el("span", { class: "wd" }, WD[D(e.day).getUTCDay()])),
    el("span", { class: "txt" }, when && el("span", { class: "when" }, when), mark ? highlight(e.text, mark) : e.text,
      e.fav && el("span", { class: "fav" }, "Избранное")));
}
function highlight(text, q) {
  const out = [], low = text.toLowerCase();
  let at = 0, i;
  while ((i = low.indexOf(q, at)) >= 0) { out.push(text.slice(at, i), el("mark", {}, text.slice(i, i + q.length))); at = i + q.length; }
  return [...out, text.slice(at)];
}
/** Записи одного дня стоят под одним числом. */
const rows = (list, opt = {}) => list.map((e, i) => entryRow(e, { ...opt, first: !i || list[i - 1].day !== e.day }));

function openEntry(e) {
  const text = el("textarea", { "aria-label": "Текст записи", maxlength: "10000" });
  text.value = e.text;
  const day = el("input", { type: "date", class: "field", "aria-label": "День", max: S.today, required: true });
  day.value = e.day;
  let fav = e.fav;
  const favBtn = el("button", { class: "chip", "aria-pressed": String(fav), onclick: () => { fav = !fav; favBtn.setAttribute("aria-pressed", String(fav)); } }, "Избранное");
  const save = el("button", {
    class: "main-btn", onclick: async () => {
      if (!text.value.trim() || !day.value) return toast("Нужны и текст, и день");
      save.disabled = true;
      const ok = await act(async () => Object.assign(e, await api("PATCH", `/entries/${e.id}`, { text: text.value, day: day.value, fav })));
      save.disabled = false;
      if (!ok) return;
      index(); sheet.close(); draw(); toast("Сохранил");
    },
  }, "Сохранить");
  const del = el("button", {
    class: "plain del", onclick: async () => {
      if (!await act(() => api("DELETE", `/entries/${e.id}`))) return;
      S.entries = S.entries.filter((x) => x !== e);
      index(); sheet.close(); draw();
      toast("Удалил", "Вернуть", () => act(async () => { await create(e.text, e.day, e.fav); draw(); }));
    },
  }, "Удалить");
  sheet.replaceChildren(text, el("div", { class: "row" }, day, favBtn), save,
    el("div", { class: "row" }, del, el("button", { class: "plain", onclick: () => sheet.close() }, "Закрыть")));
  sheet.showModal();
  text.style.height = text.scrollHeight + 2 + "px";
  sheet.focus();
  back();
}
sheet.addEventListener("click", (ev) => { if (ev.target === sheet && ev.offsetY < 0) sheet.close(); });
sheet.addEventListener("close", () => { document.body.append(toastBox); back(); });

async function create(text, day, fav = false) {
  S.entries.push(await api("POST", "/entries", { text, day, fav }));
  index();
}

/* ---------- Сегодня ---------- */
const DRAFT = "draft";
function viewToday() {
  const isToday = pickDay === S.today;
  const area = el("textarea", { placeholder: S.settings.question || S.settings.standard, "aria-label": "Новая запись", maxlength: "10000" });
  try { area.value = localStorage.getItem(DRAFT) || ""; } catch { /* хранилище закрыто */ }
  const keep = () => { try { localStorage.setItem(DRAFT, area.value); } catch { /* хранилище закрыто */ } };
  const fit = () => { area.style.height = "auto"; area.style.height = area.scrollHeight + 2 + "px"; btn.disabled = !area.value.trim(); };
  const btn = el("button", {
    class: "main-btn", onclick: async () => {
      btn.disabled = true;
      if (!await act(() => create(area.value, pickDay))) { btn.disabled = false; return; }
      area.value = ""; keep(); haptic("success"); draw();
    },
  }, isToday ? "Записать" : `Записать за ${near(pickDay)}`);
  area.addEventListener("input", () => { keep(); fit(); });

  const choose = (day) => { pickDay = day; draw(); };
  const week = [];
  for (let i = 6; i >= 0; i--) {
    const day = shift(S.today, -i), d = D(day);
    week.push(el("button", { "aria-pressed": String(day === pickDay), "aria-label": human(day), style: `color:var(--soft);${thread(d.getUTCMonth())}`, onclick: () => choose(day) },
      WD[d.getUTCDay()], tint(cross(weight(day))), String(d.getUTCDate())));
  }
  const other = el("input", { type: "date", max: S.today, "aria-label": "Другой день", onchange: (ev) => ev.target.value && ev.target.value <= S.today && choose(ev.target.value) });
  other.value = pickDay;
  const far = pickDay < shift(S.today, -6);

  const [, m, d] = ymd(pickDay);
  const list = byDay.get(pickDay) || [];
  const past = memories();
  show(
    el("h1", {}, `${d} ${MON_GEN[m - 1]}`),
    el("p", { class: "sub" }, (isToday ? "сегодня, " : pickDay === shift(S.today, -1) ? "вчера, " : "") + WD_FULL[D(pickDay).getUTCDay()] + (ymd(pickDay)[0] !== ymd(S.today)[0] ? `, ${ymd(pickDay)[0]}` : "")),
    el("div", { class: "week" }, week, el("label", { "aria-pressed": String(far) }, "другой", el("br"), "день", other)),
    area, btn,
    list.length > 0 && el("div", { style: "margin-top:18px" }, list.map((e) => entryRow(e, { solo: true }))),
    past.length > 0 && el("h2", {}, "В этот день"),
    past.map(([label, e]) => entryRow(e, { solo: true, when: `${label}, ${human(e.day)}` })),
    S.entries.length > 5 && el("h2", {}, "Наугад"),
    S.entries.length > 5 && [
      memory && S.entries.includes(memory) && entryRow(memory, { solo: true, when: human(memory.day) }),
      el("button", { class: "link", onclick: () => { let e; do e = S.entries[Math.floor(Math.random() * S.entries.length)]; while (e === memory); memory = e; draw(true); } }, memory ? "Ещё одну" : "Достать запись"),
    ],
  );
  fit();
}
function tint(svg) { svg.style.color = "var(--thread)"; return svg; }

/** То же число месяц, три и полгода назад, год назад и раньше. */
function memories() {
  const [y, m, d] = ymd(S.today), out = [];
  const add = (label, back) => {
    const t = new Date(Date.UTC(y, m - 1 - back, d, 12));
    if (t.getUTCDate() === d) for (const e of byDay.get(iso(t)) || []) out.push([label, e]);
  };
  const first = S.entries.length ? ymd(S.entries.at(-1).day)[0] : y;
  for (let n = y - first; n > 0; n--) add(`${n} ${plural(n, "год", "года", "лет")} назад`, n * 12);
  add("полгода назад", 6); add("три месяца назад", 3); add("месяц назад", 1);
  return out;
}

/* ---------- Год и месяц ---------- */
const daysIn = (y, m) => new Date(Date.UTC(y, m + 1, 0)).getUTCDate();
const lead = (y, m) => (new Date(Date.UTC(y, m, 1)).getUTCDay() + 6) % 7;
const isoOf = (y, m, d) => `${y}-${String(m + 1).padStart(2, "0")}-${String(d).padStart(2, "0")}`;

function miniMonth(y, m) {
  let out = "", n = 0;
  for (let d = 1, p = lead(y, m); d <= daysIn(y, m); d++, p++) {
    const w = weight(isoOf(y, m, d));
    if (w) n++;
    out += `<g transform="translate(${(p % 7) * 16} ${Math.floor(p / 7) * 16})">${STITCH[w]}</g>`;
  }
  const t = document.createElement("template");
  t.innerHTML = `<svg class="cross" viewBox="0 0 112 96" aria-hidden="true">${out}</svg>`;
  return el("button", { style: thread(m), class: isoOf(y, m, 1) > S.today ? "future" : null, "aria-label": `${MON[m]}, дней с записью: ${n}`, onclick: () => { month = [y, m]; go(); } },
    el("div", { class: "stitch" }, MON[m]), t.content.firstChild);
}
function streaks() {
  let best = 0, run = 0, prev = null;
  for (const day of [...byDay.keys()].sort()) { run = prev && shift(prev, 1) === day ? run + 1 : 1; best = Math.max(best, run); prev = day; }
  // Сегодня ещё можно успеть, поэтому серия жива, если есть вчерашняя запись
  return { best, now: prev && prev >= shift(S.today, -1) ? run : 0 };
}
function viewYear() {
  if (month) return viewMonth(...month);
  const thisYear = ymd(S.today)[0], first = S.entries.length ? ymd(S.entries.at(-1).day)[0] : thisYear;
  const days = [...byDay.keys()].filter((d) => d.startsWith(year + "-")).length;
  const inYear = S.entries.filter((e) => e.day.startsWith(year + "-"));
  const { best, now } = streaks();
  const facts = [
    [days, plural(days, "день", "дня", "дней") + ` с записью в ${year}`],
    [now, plural(now, "день", "дня", "дней") + " подряд сейчас"],
    [best, plural(best, "день", "дня", "дней") + ", самая длинная серия"],
    [inYear.filter((e) => e.fav).length, `в избранном за ${year}`],
  ];
  show(
    el("div", { class: "row" }, el("h1", {}, String(year)), el("div", { class: "year-nav" },
      el("button", { "aria-label": "Предыдущий год", disabled: year <= first, onclick: () => { year--; draw(); } }, "‹"),
      el("button", { "aria-label": "Следующий год", disabled: year >= thisYear, onclick: () => { year++; draw(); } }, "›"))),
    el("p", { class: "sub" }, "Каждый день с записью здесь стежок"),
    el("div", { class: "canvas" }, MON.map((_, m) => miniMonth(year, m))),
    el("p", { class: "legend" }, [[1, "пара слов"], [2, "запись"], [3, "длинная запись"]].map(([w, t]) => el("span", {}, cross(w), t))),
    el("dl", { class: "facts" }, facts.map(([n, t]) => el("div", {}, el("dd", { class: "stitch" }, String(n)), el("dt", {}, t)))),
  );
}
function viewMonth(y, m) {
  const cells = [];
  for (let i = 0; i < lead(y, m); i++) cells.push(el("span"));
  for (let d = 1; d <= daysIn(y, m); d++) {
    const day = isoOf(y, m, d), w = weight(day);
    cells.push(el("button", {
      class: day === S.today ? "today" : null, disabled: day > S.today, "aria-label": human(day) + (w ? "" : ", записи нет"),
      onclick: () => {
        if (!w) { pickDay = day; month = null; tab = "today"; return go(); }
        const row = main.querySelector(`.entry[data-day="${day}"]`);
        row.scrollIntoView({ block: "center" });
        row.classList.remove("flash"); void row.offsetWidth; row.classList.add("flash");
      },
    }, cross(w), el("b", {}, String(d))));
  }
  const list = S.entries.filter((e) => e.day.startsWith(isoOf(y, m, 1).slice(0, 7)));
  show(
    el("button", { class: "link", onclick: () => { month = null; go(); } }, `‹ ${y}`),
    el("h1", { style: thread(m) + ";color:var(--thread)" }, MON[m]),
    el("div", { class: "cal", style: thread(m) }, ["пн", "вт", "ср", "чт", "пт", "сб", "вс"].map((t) => el("i", {}, t)), cells),
    el("div", { style: "margin-top:16px" }, list.length ? rows(list) : el("p", { class: "empty" }, "В этом месяце записей нет. Нажми на день, чтобы добавить.")),
  );
}

/* ---------- Записи ---------- */
function viewList() {
  const box = el("div");
  const input = el("input", { class: "field", type: "search", placeholder: "Поиск по записям", "aria-label": "Поиск", enterkeyhint: "search" });
  input.value = query;
  const fav = el("button", { class: "chip", "aria-pressed": String(favOnly), onclick: () => { favOnly = !favOnly; fav.setAttribute("aria-pressed", String(favOnly)); shown = 60; fill(); } }, "Избранное");
  input.addEventListener("input", () => { query = input.value; shown = 60; fill(); });
  const fill = () => {
    const q = query.trim().toLowerCase();
    const list = S.entries.filter((e) => (!favOnly || e.fav) && (!q || e.text.toLowerCase().includes(q)));
    const groups = new Map();
    for (const e of list.slice(0, shown)) { const k = e.day.slice(0, 7); groups.has(k) ? groups.get(k).push(e) : groups.set(k, [e]); }
    box.replaceChildren(
      ...((q || favOnly) && list.length ? [el("p", { class: "sub" }, `${plural(list.length, "Нашлась", "Нашлись", "Нашлось")} ${list.length} ${plural(list.length, "запись", "записи", "записей")}`)] : []),
      ...[...groups].flatMap(([k, es]) => {
        const [y, m] = k.split("-").map(Number);
        return [el("h2", { style: thread(m - 1) + ";color:var(--thread)" }, MON[m - 1] + (y === ymd(S.today)[0] ? "" : ` ${y}`)), ...rows(es, { mark: q })];
      }),
      ...(list.length > shown ? [el("button", { class: "link", onclick: () => { shown += 200; fill(); } }, `Показать ещё, осталось ${list.length - shown}`)] : []),
      ...(!list.length ? [el("p", { class: "empty" }, q ? "Ничего не нашлось. Попробуй часть слова." : favOnly ? "Здесь будут записи, которые отметишь избранными: открой запись и нажми «Избранное»." : "Записей пока нет. Ответь боту в чате или напиши на вкладке «Сегодня».")] : []),
    );
  };
  show(el("h1", {}, "Записи"), el("div", { class: "find" }, input, fav), box);
  fill();
}

/* ---------- Настройки ---------- */
const IDEAS = ["Как прошёл день?", "Что сегодня запомнилось?", "За что спасибо этому дню?"];
function viewSettings() {
  const s = S.settings;
  const save = async (change) => {
    const ok = await act(async () => { S.settings = await api("PATCH", "/settings", change); });
    if (ok) toast("Сохранил");
    draw(true);
  };
  const time = el("input", { type: "time", class: "field", id: "time", required: true });
  time.value = s.time;
  time.addEventListener("blur", () => { if (time.value && time.value !== s.time) save({ time: time.value }); });
  const q = el("textarea", { id: "q", rows: "2", maxlength: "200", placeholder: s.standard });
  q.value = s.question;
  q.addEventListener("blur", (ev) => { if (q.value.trim() !== s.question && !ev.relatedTarget?.closest?.(".ideas")) save({ question: q.value }); });
  const sw = el("input", { type: "checkbox", class: "switch", id: "on", role: "switch", onchange: () => save({ enabled: sw.checked }) });
  sw.checked = s.enabled;
  const send = el("button", { class: "link", onclick: async () => { send.disabled = true; if (await act(() => api("POST", "/export"))) toast("Файл пришёл в чат с ботом"); send.disabled = false; } }, "Прислать файл в чат");
  show(
    el("h1", {}, "Настройки"),
    el("div", { class: "set row" }, el("div", {}, el("label", { for: "on" }, "Спрашивать каждый день"), el("p", {}, s.enabled ? "Вопрос приходит в чат с ботом" : "Сейчас бот молчит, но записи принимает")), sw),
    el("div", { class: "set row" }, el("div", {}, el("label", { for: "time" }, "Во сколько"), el("p", {}, "По новосибирскому времени")), time),
    el("div", { class: "set" }, el("label", { for: "q" }, "Что спрашивать"), q,
      el("div", { class: "ideas" }, IDEAS.map((t) => el("button", { onclick: () => save({ question: t }) }, t)), s.question && el("button", { onclick: () => save({ question: "" }) }, "Вернуть обычный"))),
    el("div", { class: "set" }, el("label", {}, "Весь дневник одним файлом"), el("p", {}, `${S.entries.length} ${plural(S.entries.length, "запись", "записи", "записей")}, обычный текст`), send),
  );
}

/* ---------- навигация ---------- */
const VIEWS = { today: ["Сегодня", viewToday], year: ["Год", viewYear], list: ["Записи", viewList], settings: ["Настройки", viewSettings] };
function draw(still) {
  const y = scrollY;
  VIEWS[tab][1]();
  tabs.hidden = false;
  tabs.replaceChildren(el("div", {}, Object.entries(VIEWS).map(([k, [name]]) =>
    el("button", { "aria-current": k === tab ? "page" : null, onclick: () => { if (k === "today") pickDay = S.today; month = null; tab = k; go(); } }, name))));
  if (still === true) scrollTo(0, y);
  back();
}
function go() { draw(); scrollTo(0, 0); }
function back() { try { sheet.open || month ? tg.BackButton.show() : tg.BackButton.hide(); } catch { /* старый клиент */ } }

function theme() {
  document.documentElement.classList.toggle("dark", tg.colorScheme === "dark");
  const cloth = getComputedStyle(document.documentElement).getPropertyValue("--cloth").trim();
  try { tg.setHeaderColor(cloth); tg.setBackgroundColor(cloth); tg.setBottomBarColor?.(cloth); } catch { /* старый клиент */ }
}

async function start() {
  show(el("p", { class: "wait" }, "Открываю дневник…"));
  try { await load(); go(); } catch (e) {
    show(el("div", { class: "wait" }, el("p", {}, e.message), el("button", { class: "link", onclick: start }, "Попробовать ещё раз")));
  }
}
// Вернулся из чата: там могла появиться новая запись. Недописанное не трогаем.
document.addEventListener("visibilitychange", async () => {
  if (document.hidden || !S || sheet.open) return;
  const typing = document.activeElement?.matches?.("textarea,input");
  try { await load(); if (!typing && !sheet.open) draw(true); } catch { /* обновится в другой раз */ }
});

tg.ready(); tg.expand();
try { tg.disableVerticalSwipes?.(); } catch { /* старый клиент */ }
tg.onEvent("themeChanged", () => { theme(); if (S && !sheet.open) draw(true); });
tg.BackButton.onClick(() => { if (sheet.open) sheet.close(); else { month = null; go(); } });
theme();
start();
