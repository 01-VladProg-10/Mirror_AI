type WidgetAction = {
  name: string;
  widget?: string;
  title?: string;
  body?: string;
};

type SavedWidget = {
  widget: string;
  title: string;
  body: string;
};

const TITLES: Record<string, string> = {
  weather: "Pogoda",
  calendar: "Kalendarz",
  tasks: "Na dziś",
};

const STORAGE_KEY = "mirror-widgets";

export function restoreWidgets(): void {
  for (const item of readSaved()) {
    upsert(item.widget, item.title, item.body);
  }
}

export function applyWidgets(actions: WidgetAction[]): void {
  const saved = new Map(readSaved().map((item) => [item.widget, item]));
  for (const action of actions) {
    if (action.name === "show_calendar") {
      saveShown(saved, "calendar", action.title || TITLES.calendar, action.body || "");
    }
    if (action.name === "show_tasks") {
      saveShown(saved, "tasks", action.title || TITLES.tasks, action.body || "");
    }
    if (action.name === "show_widget" && action.widget && action.widget in TITLES) {
      saveShown(
        saved,
        action.widget,
        action.title || TITLES[action.widget],
        action.body || "",
      );
    }
    if (action.name === "hide_widget" && action.widget === "all") {
      saved.clear();
      hideAll();
    }
    if (action.name === "hide_widget" && action.widget && action.widget in TITLES) {
      saved.delete(action.widget);
      hide(action.widget);
    }
  }
  writeSaved([...saved.values()]);
}

function saveShown(saved: Map<string, SavedWidget>, widget: string, title: string, body: string): void {
  saved.set(widget, { widget, title, body });
  upsert(widget, title, body);
}

function upsert(widget: string, title: string, body: string): void {
  const root = document.querySelector<HTMLElement>("#widgets");
  if (!root) {
    return;
  }
  let card = root.querySelector<HTMLElement>(`[data-widget="${widget}"]`);
  if (!card) {
    card = document.createElement("article");
    card.className = "widget";
    card.dataset.widget = widget;
    const heading = document.createElement("h2");
    const copy = document.createElement("p");
    card.append(heading, copy);
    root.append(card);
  }
  const heading = card.querySelector("h2");
  const copy = card.querySelector("p");
  if (heading) {
    heading.textContent = title;
  }
  if (copy) {
    copy.textContent = body;
  }
  card.hidden = false;
}

function hide(widget: string): void {
  const card = document.querySelector<HTMLElement>(`#widgets [data-widget="${widget}"]`);
  if (card) {
    card.hidden = true;
  }
}

function hideAll(): void {
  document.querySelectorAll<HTMLElement>("#widgets .widget").forEach((card) => {
    card.hidden = true;
  });
}

function readSaved(): SavedWidget[] {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY);
    const parsed = raw ? JSON.parse(raw) : [];
    if (!Array.isArray(parsed)) {
      return [];
    }
    return parsed.filter(
      (item) => item && typeof item.widget === "string" && item.widget in TITLES,
    );
  } catch {
    return [];
  }
}

function writeSaved(items: SavedWidget[]): void {
  try {
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(items));
  } catch {
    /* Lustro działa dalej, tylko bez pamięci widżetów po odświeżeniu. */
  }
}
