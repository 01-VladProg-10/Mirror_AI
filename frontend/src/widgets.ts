type WeatherData = {
  city: string; spoken_city?: string; temperature: number; feels_like: number; humidity: number;
  wind_speed: number; cloud_cover: number; rain_probability: number | null;
  rain_label: string; condition: string; icon: string; updated_at: string;
};
type CalendarEvent = { title: string; date: string; time: string };
type CalendarData = { date: string; today: CalendarEvent[]; upcoming: CalendarEvent[] };
type WidgetAction = { name: string; widget?: string; title?: string; body?: string; data?: unknown };
type SavedWidget = { widget: string; title: string; body: string; data?: unknown; visible: boolean };

const TITLES: Record<string, string> = { weather: "Pogoda", calendar: "Kalendarz", tasks: "Na dziś" };
const STORAGE_KEY = "mirror-widgets-v3";
const CITY_KEY = "mirror-weather-city";
const ICONS: Record<string, string> = {
  sun: '<circle cx="24" cy="24" r="7"/><path d="M24 3v6m0 30v6M3 24h6m30 0h6M9 9l4 4m22 22 4 4M39 9l-4 4M13 35l-4 4"/>',
  cloud: '<path d="M14 35h24a8 8 0 0 0 0-16 13 13 0 0 0-25-3 9.5 9.5 0 0 0 1 19Z"/>',
  "partly-cloudy": '<circle cx="32" cy="13" r="6"/><path d="M32 2v3m0 16v3M21 13h3m16 0h3M24 5l2 2m12 12 2 2M40 5l-2 2M12 37h25a8 8 0 0 0 0-16 12 12 0 0 0-23-3 9.5 9.5 0 0 0-2 19Z"/>',
  rain: '<path d="M14 30h24a8 8 0 0 0 0-16 13 13 0 0 0-25-3 9.5 9.5 0 0 0 1 19Z"/><path d="m17 37-2 5m10-5-2 5m10-5-2 5"/>',
  snow: '<path d="M14 29h24a8 8 0 0 0 0-16 13 13 0 0 0-25-3 9.5 9.5 0 0 0 1 19Z"/><path d="M17 37v6m-3-3h6m9-3v6m-3-3h6"/>',
  storm: '<path d="M14 29h24a8 8 0 0 0 0-16 13 13 0 0 0-25-3 9.5 9.5 0 0 0 1 19Z"/><path d="m26 32-6 9h6l-3 6"/>',
  fog: '<path d="M14 25h24a8 8 0 0 0 0-16 13 13 0 0 0-25-3 9.5 9.5 0 0 0-2 19Z"/><path d="M8 32h32M12 39h28"/>',
  calendar: '<rect x="7" y="10" width="34" height="32" rx="4"/><path d="M7 20h34M16 5v10M32 5v10M16 28h6m4 0h6M16 35h6"/>',
  tasks: '<rect x="8" y="9" width="32" height="33" rx="4"/><path d="m15 26 4 4 6-7m3 8h6"/>',
};

export function restoreWidgets(): void {
  const saved = readSaved();
  for (const item of saved.values()) if (item.visible) render(item);
  void refreshCalendar();
  window.setInterval(() => { void refreshCalendar(); }, 60_000);
}

export function selectedWeatherCity(): string {
  try { return localStorage.getItem(CITY_KEY) || ""; } catch { return ""; }
}

export function applyWidgets(actions: WidgetAction[]): void {
  const saved = readSaved();
  for (const action of actions) {
    if (action.name === "hide_widget") {
      const targets = action.widget === "all" ? Object.keys(TITLES) : [action.widget || ""];
      for (const widget of targets) {
        if (!(widget in TITLES)) continue;
        saved.set(widget, { ...(saved.get(widget) || blank(widget)), visible: false });
        hide(widget);
      }
      continue;
    }
    const widget = action.name === "show_calendar" ? "calendar"
      : action.name === "show_tasks" ? "tasks" : action.widget;
    if (!(action.name === "show_widget" || action.name === "show_calendar" || action.name === "show_tasks" || action.name === "update_widget" || action.name === "refresh_widget") || !widget || !(widget in TITLES)) continue;
    if (widget === "weather" && (action.name === "update_widget" || action.name === "refresh_widget") && !validWeather(action.data)) continue;
    const old = saved.get(widget) || blank(widget);
    const item: SavedWidget = { ...old, title: action.title || TITLES[widget], body: action.body || old.body,
      data: action.data ?? old.data, visible: action.name === "refresh_widget" ? old.visible : true };
    saved.set(widget, item);
    if (item.visible) render(item);
    if (widget === "weather" && action.name === "update_widget" && validWeather(action.data)) {
      try { localStorage.setItem(CITY_KEY, action.data.spoken_city || action.data.city); } catch { /* Optional persistence. */ }
    }
  }
  writeSaved(saved);
}

async function refreshCalendar(): Promise<void> {
  try {
    const response = await fetch("/api/widgets/calendar/", { signal: AbortSignal.timeout(6000) });
    if (!response.ok) return;
    const payload = (await response.json()) as { ok: boolean; data?: unknown };
    if (!payload.ok || !validCalendar(payload.data)) return;
    const saved = readSaved();
    const old = saved.get("calendar") || blank("calendar");
    const item = { ...old, data: payload.data };
    saved.set("calendar", item);
    writeSaved(saved);
    if (item.visible) render(item);
  } catch { /* Keep the last valid schedule when the backend is unavailable. */ }
}

function render(item: SavedWidget): void {
  const root = document.querySelector<HTMLElement>("#widgets");
  if (!root) return;
  let card = root.querySelector<HTMLElement>(`[data-widget="${item.widget}"]`);
  if (!card) {
    card = document.createElement("article");
    card.className = "widget";
    card.dataset.widget = item.widget;
    root.append(card);
  }
  card.classList.remove("is-leaving");
  card.hidden = false;
  if (item.widget === "weather" && validWeather(item.data)) renderWeather(card, item.data);
  else if (item.widget === "calendar") renderCalendar(card, validCalendar(item.data) ? item.data : emptyCalendar());
  else renderText(card, item.title, item.body);
}

function renderWeather(card: HTMLElement, data: WeatherData): void {
  card.replaceChildren();
  card.append(header("Pogoda", data.icon));
  const hero = element("div", "weather-hero");
  hero.append(element("span", "weather-temperature", `${data.temperature}°`), element("span", "weather-condition", data.condition));
  const metrics = element("dl", "weather-metrics");
  metric(metrics, "Odczuwalna", `${data.feels_like}°`);
  metric(metrics, "Wilgotność", `${data.humidity}%`);
  metric(metrics, "Wiatr", `${data.wind_speed} km/h`);
  metric(metrics, "Zachmurzenie", `${data.cloud_cover}%`);
  if (data.rain_probability !== null) metric(metrics, `Opady · ${data.rain_label.toLowerCase()}`, `${data.rain_probability}%`);
  card.append(element("h3", "widget-city", data.city), hero, metrics,
    element("p", "widget-updated", `Sprawdzono: ${formatUpdate(data.updated_at)}`));
}

function renderCalendar(card: HTMLElement, data: CalendarData): void {
  card.replaceChildren();
  card.append(header("Kalendarz", "calendar"), element("p", "calendar-date", formatDate(data.date)),
    element("h3", "calendar-section", "Dzisiaj"));
  if (!data.today.length) card.append(element("p", "calendar-empty", "Brak zaplanowanych wydarzeń na dziś."));
  else card.append(eventList(data.today, false));
  if (data.upcoming.length) card.append(element("h3", "calendar-section", "Nadchodzące"), eventList(data.upcoming, true));
}

function renderText(card: HTMLElement, title: string, body: string): void {
  card.replaceChildren(header(title, "tasks"), element("p", "widget-copy", body));
}

function eventList(events: CalendarEvent[], showDate: boolean): HTMLElement {
  const list = element("ul", "calendar-events");
  for (const event of events) {
    const row = element("li", "calendar-event");
    row.append(element("span", "event-time", showDate ? formatShortDate(event.date, event.time) : event.time || "Cały dzień"),
      element("span", "event-title", event.title));
    list.append(row);
  }
  return list;
}

function metric(list: HTMLElement, label: string, value: string): void {
  const pair = element("div", "weather-metric");
  pair.append(element("dt", "", label), element("dd", "", value));
  list.append(pair);
}

function header(title: string, icon: string): HTMLElement {
  const head = element("div", "widget-head");
  const glyph = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  glyph.setAttribute("viewBox", "0 0 48 48");
  glyph.setAttribute("aria-hidden", "true");
  glyph.classList.add("widget-icon");
  glyph.innerHTML = ICONS[icon] || ICONS.cloud;
  head.append(element("h2", "", title), glyph);
  return head;
}

function element<K extends keyof HTMLElementTagNameMap>(tag: K, className = "", text = ""): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
}

function hide(widget: string): void {
  const card = document.querySelector<HTMLElement>(`#widgets [data-widget="${widget}"]`);
  if (!card || card.hidden) return;
  card.classList.add("is-leaving");
  window.setTimeout(() => { if (card.classList.contains("is-leaving")) card.hidden = true; }, 220);
}

function blank(widget: string): SavedWidget {
  return { widget, title: TITLES[widget], body: "", visible: false };
}

function readSaved(): Map<string, SavedWidget> {
  try {
    const parsed: unknown = JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]");
    if (!Array.isArray(parsed)) return new Map();
    return new Map(parsed.filter((item) => item && typeof item.widget === "string" && item.widget in TITLES && typeof item.visible === "boolean")
      .map((item) => [item.widget, item as SavedWidget]));
  } catch { return new Map(); }
}

function writeSaved(saved: Map<string, SavedWidget>): void {
  try { localStorage.setItem(STORAGE_KEY, JSON.stringify([...saved.values()])); } catch { /* Optional persistence. */ }
}

function validWeather(value: unknown): value is WeatherData {
  if (!value || typeof value !== "object") return false;
  const data = value as Record<string, unknown>;
  return typeof data.city === "string" && !!data.city.trim() && typeof data.condition === "string"
    && typeof data.icon === "string" && typeof data.updated_at === "string" && typeof data.rain_label === "string"
    && ["temperature", "feels_like", "humidity", "wind_speed", "cloud_cover"].every((key) => typeof data[key] === "number" && Number.isFinite(data[key]))
    && (data.rain_probability === null || (typeof data.rain_probability === "number" && Number.isFinite(data.rain_probability)));
}

function validCalendar(value: unknown): value is CalendarData {
  if (!value || typeof value !== "object") return false;
  const data = value as Record<string, unknown>;
  const events = (rows: unknown): boolean => Array.isArray(rows) && rows.every((row) => row && typeof row.title === "string" && typeof row.date === "string" && typeof row.time === "string");
  return typeof data.date === "string" && events(data.today) && events(data.upcoming);
}

function emptyCalendar(): CalendarData {
  return { date: new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Warsaw", year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date()), today: [], upcoming: [] };
}

function formatDate(value: string): string {
  const date = new Date(`${value}T12:00:00+01:00`);
  return Number.isNaN(date.getTime()) ? value : new Intl.DateTimeFormat("pl-PL", { weekday: "long", day: "numeric", month: "long", year: "numeric", timeZone: "Europe/Warsaw" }).format(date);
}

function formatShortDate(value: string, time: string): string {
  const date = new Date(`${value}T12:00:00+01:00`);
  const label = Number.isNaN(date.getTime()) ? value : new Intl.DateTimeFormat("pl-PL", { day: "numeric", month: "short", timeZone: "Europe/Warsaw" }).format(date);
  return time ? `${label}, ${time}` : label;
}

function formatUpdate(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "teraz" : new Intl.DateTimeFormat("pl-PL", { hour: "2-digit", minute: "2-digit", timeZone: "Europe/Warsaw" }).format(date);
}
