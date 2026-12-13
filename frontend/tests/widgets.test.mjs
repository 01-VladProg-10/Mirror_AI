import assert from "node:assert/strict";
import test from "node:test";

class FakeElement {
  constructor(tag = "div") {
    this.tagName = tag;
    this.children = [];
    this.dataset = {};
    this.hidden = false;
    this.textContent = "";
    this.classes = new Set();
    this.classList = {
      add: (value) => this.classes.add(value),
      remove: (value) => this.classes.delete(value),
      contains: (value) => this.classes.has(value),
    };
  }
  set className(value) { this.classes = new Set(value.split(/\s+/)); }
  get className() { return [...this.classes].join(" "); }
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; }
  setAttribute() {}
  set innerHTML(value) { this.markup = value; }
  querySelector(selector) {
    const widget = selector.match(/\[data-widget="([^"]+)"\]/)?.[1];
    return widget ? this.children.find((child) => child.dataset.widget === widget) || null : null;
  }
}

const root = new FakeElement();
const storage = new Map();
globalThis.document = {
  querySelector: (selector) => selector === "#widgets" ? root : root.querySelector(selector),
  createElement: (tag) => new FakeElement(tag),
  createElementNS: (_, tag) => new FakeElement(tag),
};
globalThis.window = { setInterval: () => 0, setTimeout: (callback) => { callback(); return 0; } };
globalThis.localStorage = {
  getItem: (key) => storage.get(key) ?? null,
  setItem: (key, value) => storage.set(key, value),
};
globalThis.fetch = async () => { throw new Error("Serwer niedostępny"); };

const { restoreWidgets, applyWidgets, selectedWeatherCity } = await import("../src/widgets.ts");
const weather = (city) => ({
  city, temperature: 8, feels_like: 6, humidity: 70, wind_speed: 12,
  cloud_cover: 30, rain_probability: 40, rain_label: "Dziś",
  condition: "z niewielkim zachmurzeniem", icon: "partly-cloudy",
  updated_at: "2026-12-14T12:00:00+01:00",
});

function texts(node) {
  return [node.textContent, ...node.children.flatMap(texts)].join(" ");
}

test("widżety są ukryte przy pierwszym uruchomieniu", () => {
  restoreWidgets();
  assert.equal(root.querySelector('[data-widget="calendar"]'), null);
  assert.equal(root.querySelector('[data-widget="weather"]'), null);
  applyWidgets([{ name: "show_widget", widget: "calendar" }]);
  assert.match(texts(root.querySelector('[data-widget="calendar"]')), /Brak zaplanowanych wydarzeń na dziś/);
});

test("pytanie pogodowe nie odsłania ukrytego widżetu", () => {
  applyWidgets([{ name: "refresh_widget", widget: "weather", data: weather("Warszawa") }]);
  assert.equal(root.querySelector('[data-widget="weather"]'), null);
});

test("kolejne miasta aktualizują tę samą kartę pogody", () => {
  applyWidgets([{ name: "update_widget", widget: "weather", data: weather("Warszawa") }]);
  const card = root.querySelector('[data-widget="weather"]');
  assert.match(texts(card), /Warszawa/);
  applyWidgets([{ name: "update_widget", widget: "weather", data: weather("Kraków") }]);
  assert.equal(root.children.filter((child) => child.dataset.widget === "weather").length, 1);
  assert.equal(root.querySelector('[data-widget="weather"]'), card);
  assert.match(texts(card), /Kraków/);
  assert.doesNotMatch(texts(card), /Warszawa/);
  assert.equal(root.querySelector('[data-widget="calendar"]').hidden, false);
  applyWidgets([{ name: "refresh_widget", widget: "weather", data: weather("Opole") }]);
  assert.match(texts(card), /Opole/);
  assert.equal(selectedWeatherCity(), "Kraków");
});

test("błędne dane nie zastępują ostatniej prognozy", () => {
  applyWidgets([{ name: "update_widget", widget: "weather", data: { city: "Opole" } }]);
  assert.match(texts(root.querySelector('[data-widget="weather"]')), /Opole/);
});

test("wydarzenia kalendarza i ukrywanie kart działają niezależnie", () => {
  applyWidgets([{ name: "show_widget", widget: "calendar", data: {
    date: "2026-12-14", today: [{ title: "Spotkanie", date: "2026-12-14", time: "09:30" }],
    upcoming: [{ title: "Wizyta", date: "2026-12-15", time: "14:00" }],
  } }]);
  const calendar = root.querySelector('[data-widget="calendar"]');
  assert.match(texts(calendar), /Spotkanie/);
  assert.match(texts(calendar), /Wizyta/);
  applyWidgets([{ name: "hide_widget", widget: "weather" }]);
  assert.equal(root.querySelector('[data-widget="weather"]').hidden, true);
  applyWidgets([{ name: "refresh_widget", widget: "weather", data: weather("Gdańsk") }]);
  assert.equal(root.querySelector('[data-widget="weather"]').hidden, true);
  assert.equal(calendar.hidden, false);
  applyWidgets([{ name: "hide_widget", widget: "calendar" }]);
  assert.equal(calendar.hidden, true);
  restoreWidgets();
  assert.equal(calendar.hidden, true);
});
