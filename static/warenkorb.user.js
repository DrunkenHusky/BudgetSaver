// ==UserScript==
// @name         Rappen · Warenkorb
// @namespace    rappen.local
// @version      1.0.0
// @description  Bestätigte Packungen auf Migros-Produktseiten einfüllen und Coop-Einkäufe begleiten.
// @match        https://www.migros.ch/de/product/*
// @match        https://www.coop.ch/de/p/*
// @match        https://www.coop.ch/de/*/p/*
// @run-at       document-idle
// @noframes
// @grant        none
// ==/UserScript==

(() => {
  "use strict";
  const shop = location.origin === "https://www.migros.ch" ? "migros" : "coop";
  const migros = shop === "migros";
  const base = migros ? "https://www.migros.ch/de/product/" : "https://www.coop.ch/de/p/";
  const pattern = migros ? /^\/de\/product\/(\d{12}|mo\/\d{4,9})\/?$/ : /^\/de\/(?:[\w%-]+\/)*p\/(\d{6,9})\/?$/;
  const canonical = (url) => {
    const suffix = typeof url === "string" && url.slice(base.length);
    if (!suffix || !(migros ? /^(?:\d{12}|mo\/\d{4,9})$/ : /^\d{6,9}$/).test(suffix)) return null;
    return base + suffix;
  };
  const product = () => base + (location.pathname.match(pattern)?.[1] || "");
  if (window.top !== window || location.origin !== new URL(base).origin || product() === base) return;

  const key = "rappen.warenkorb.1";
  const ttl = 20 * 60 * 1000;
  const money = (cents) => "CHF " + (cents / 100).toFixed(2);
  const integer = (n, min, max) => Number.isSafeInteger(n) && n >= min && n <= max;
  const keys = (obj, names) => obj && Object.keys(obj).sort().join(" ") === names;
  function validate(plan) {
    if (!keys(plan, "app items postcode shop version") || plan.app !== "Rappen" ||
        plan.version !== 1 || plan.shop !== shop || typeof plan.postcode !== "string" ||
        !/^[1-9]\d{3}$/.test(plan.postcode) || !Array.isArray(plan.items) ||
        !integer(plan.items.length, 1, 50)) return false;
    const urls = new Set();
    for (const item of plan.items) {
      if (!keys(item, "cents name packs url") || !item.url || canonical(item.url) !== item.url ||
          urls.has(item.url) || !integer(item.packs, 1, 20) || !integer(item.cents, 1, 100000) ||
          typeof item.name !== "string" || !item.name.trim() || item.name.length > 240 ||
          /[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]/.test(item.name)) return false;
      urls.add(item.url);
    }
    return true;
  }

  const host = document.createElement("div");
  document.body.append(host);
  const root = host.attachShadow({ mode: "open" });
  const node = (parent, tag, text = "") => {
    const el = document.createElement(tag);
    el.textContent = text;
    parent.append(el);
    return el;
  };
  node(root, "style", [
    ":host{all:initial;position:fixed;z-index:2147483646;right:12px;bottom:max(16px,env(safe-area-inset-bottom));font:16px/1.4 system-ui;color:#142e25}",
    "div{width:min(360px,calc(100vw - 24px));box-sizing:border-box;background:white;padding:16px;border-radius:16px;box-shadow:0 4px 24px #0003;max-height:70dvh;overflow:auto;overflow-wrap:anywhere}",
    "button,textarea,a{box-sizing:border-box;font:inherit;display:block;padding:10px;min-height:46px;width:100%;margin-top:8px}",
    "button{border:0;background:#07583f;color:white;cursor:pointer;border-radius:12px;font-weight:600}",
    "button.alt{background:#e5f2ec;color:#114331}button.toggle{margin-left:auto;width:auto;padding:10px 18px}",
    "a{color:#07583f}textarea{height:100px}p{margin:8px 0}details{margin:10px 0}summary{cursor:pointer;padding:12px 0}",
  ].join(""));
  const panel = node(root, "div");
  const toggle = node(root, "button", "Rappen");
  toggle.className = "toggle";
  toggle.type = "button";
  const show = (open) => {
    panel.hidden = !open;
    toggle.textContent = open ? "Ausblenden" : "Rappen";
    toggle.setAttribute("aria-expanded", String(open));
  };
  toggle.onclick = () => show(panel.hidden);

  let state;
  let timer;
  function save() {
    sessionStorage.setItem(key, JSON.stringify(state));
  }
  function clear(message = "") {
    clearTimeout(timer);
    state = null;
    show(true);
    toggle.onclick = () => show(panel.hidden);
    try { sessionStorage.removeItem(key); } catch { /* Fail closed on the next save. */ }
    render(message);
  }
  function expire() {
    timer = setTimeout(() => clear("Plan abgelaufen. Bitte Warenkorb prüfen."), state.expires - Date.now());
  }
  function button(text, action, alt = false) {
    const el = node(panel, "button", text);
    el.type = "button";
    if (alt) el.className = "alt";
    el.onclick = (event) => {
      if (event.isTrusted && el.isConnected) action();
    };
  }
  function render(message = "") {
    panel.replaceChildren();
    panel.scrollTop = 0;
    node(panel, "strong", "Rappen · " + (migros ? "Migros" : "Coop"));
    if (message) node(panel, "p", message).role = "status";
    if (!state) {
      const input = node(panel, "textarea");
      input.setAttribute("aria-label", "Rappen-Plan");
      input.placeholder = "Kopierten Rappen-Plan hier einfügen";
      input.maxLength = 40000;
      input.spellcheck = false;
      button("Plan prüfen", () => {
        let plan;
        try {
          plan = JSON.parse(input.value);
          if (!validate(plan)) throw Error();
        } catch {
          return render("Ungültiger Plan oder falscher Shop.");
        }
        state = { plan, expires: Date.now() + ttl, done: 0, attempted: false };
        try { save(); } catch { return clear("Tab-Speicher nicht verfügbar."); }
        expire();
        render();
      });
      return;
    }
    const { plan, done, attempted } = state;
    const item = plan.items[done];
    const sum = plan.items.reduce((s, i) => s + i.packs * i.cents, 0);
    node(panel, "p", "PLZ " + plan.postcode + " · " + money(sum) + " ohne Gebühren");
    const label = (i) => i.packs + " × " + i.name + " à " + money(i.cents);
    if (!migros) {
      node(panel, "p", "Coop bitte manuell befüllen. Jeden Artikel öffnen und Preis sowie Menge prüfen.");
    } else if (!item) {
      node(panel, "p", "Alle Mengen im Shop angezeigt. Bitte Warenkorb und Endpreise prüfen.");
    } else if (attempted) {
      node(panel, "p", "Gestoppt bei " + label(item) + ". Menge unklar. Warenkorb prüfen und manuell fortfahren.");
    } else {
      node(panel, "p", "Artikel " + (done + 1) + " von " + plan.items.length);
      node(panel, "strong", label(item));
      if (product() === item.url) {
        node(panel, "p", "Artikel und Lieferort im Shop prüfen. Danach öffnet sich der nächste Artikel.");
        button(item.packs + " × hinzufügen", () => fill(state, item));
      } else {
        button("Artikel öffnen", () => location.assign(item.url));
      }
    }
    const list = node(panel, "details");
    list.open = !migros || attempted;
    node(list, "summary", "Einkaufsplan ansehen");
    plan.items.forEach((i, index) => {
      node(list, "a", (index < done ? "✓ " : "") + label(i)).href = i.url;
    });
    button("Plan löschen", () => clear("Plan gelöscht. Bereits hinzugefügte Artikel bleiben im Warenkorb."), true);
  }

  // Only inspect controls inside the main product card. Exclude the sticky copy and recommendations.
  const visible = (el) => el.getBoundingClientRect().width > 0 && el.getBoundingClientRect().height > 0 &&
    el.checkVisibility({ opacityProperty: true, visibilityProperty: true }) && !el.closest("[hidden],[inert]");
  function one(parent, selector) {
    const matches = [...parent.querySelectorAll(selector)].filter(visible);
    if (matches.length > 1) throw Error("Mehrdeutige Anzeige");
    return matches[0];
  }
  function detail(item, postcode) {
    const cards = document.querySelectorAll("main.product-detail-page mo-product-detail-core-information");
    const core = cards.length === 1 && cards[0];
    if (!core || document.documentElement.lang.split("-")[0] !== "de" || product() !== item.url ||
        document.querySelector('link[rel="canonical"]')?.href !== item.url || document.hidden) return null;
    const regions = [...document.querySelectorAll("mo-fulfilment-location-selector .fulfilment-location__region")];
    if (!regions.length || !regions.every((r) => r.previousElementSibling?.textContent.trim() === "Lieferung nach" &&
        r.textContent.trim().split(/\s+/)[0] === postcode)) return null;
    const title = one(core, "mo-product-detail-title h1");
    const id = title?.id.match(/^product-detail-(\d+)-title$/)?.[1];
    const name = title?.innerText.trim().replace(/\s+/g, " ");
    if (!name || !["", " · Toilettenpapier", " · Brot", " · Geschirrspültabs"]
        .some((suffix) => item.name === name + suffix)) return null;
    // The /mo/ path contains the online order ID. Title and button share a separate product UID.
    const price = one(core, "mo-product-detail-price .sale-price .actual")?.textContent.trim().replace(/^(\d+)[.,][–-]$/, "$1.00");
    if (!id || !/^\d+[.,]\d{2}$/.test(price) || Number(price.replace(/[.,]/, "")) !== item.cents) return null;
    const boxes = core.querySelectorAll("mo-product-detail-basket-shopping-list");
    if (boxes.length !== 1) return null;
    const box = boxes[0];
    const add = one(box, 'button[data-testid="' + id + '-detail-add-button"][aria-label="Dem Warenkorb hinzufügen"]');
    const counter = one(box, 'input[type=number], input[inputmode=numeric], [role=spinbutton]');
    if (add && !counter && add.innerText.trim() === "In den Warenkorb") return { count: 0, add };
    if (!counter || add) return null;
    const value = counter.value ?? counter.getAttribute("aria-valuenow");
    if (!/^[1-9]\d?$/.test(value)) return null;
    return { count: Number(value), add: one(box, 'button[aria-label="Menge erhöhen"],button[aria-label="Anzahl erhöhen"]') };
  }

  const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  async function fill(run, item) {
    const live = () => run === state && Date.now() < run.expires && !document.hidden &&
      sessionStorage.getItem(key) === JSON.stringify(run);
    const read = () => live() && detail(item, run.plan.postcode);
    const safe = (add) => add && !add.form && !add.disabled && !add.hasAttribute("formaction") &&
      !add.closest('a,form,[aria-hidden=true],[aria-disabled=true]');
    try {
      for (let n = 0; n < item.packs; n++) {
        const before = read();
        const add = before?.add;
        if (before?.count !== n || !safe(add)) throw Error();
        panel.replaceChildren();
        show(false);
        toggle.textContent = "Stopp";
        toggle.onclick = () => clear("Abgebrochen. Bitte Warenkorb prüfen.");
        add.scrollIntoView({ block: "center", behavior: "instant" });
        await wait(250);
        const box = add.getBoundingClientRect();
        const check = read();
        if (check?.add !== add || check.count !== n || !safe(add) ||
            !add.contains(document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2))) throw Error();
        // Commit before touching the shop. Reloading an interrupted action must never repeat it.
        run.attempted = true;
        save();
        add.click();
        let confirmed = false;
        for (let poll = 0; poll < 24 && live(); poll++) {
          await wait(200);
          const count = read()?.count;
          if (!live()) throw Error();
          if (count === n + 1) {
            await wait(500);
            confirmed = read()?.count === n + 1;
            break;
          }
          if (count != null && count !== n) break;
        }
        if (!confirmed) throw Error();
      }
      if (!live()) throw Error();
      run.done++;
      run.attempted = false;
      save();
      render();
      if (run.plan.items[run.done]) location.assign(run.plan.items[run.done].url);
    } catch {
      if (state === run) render(run.attempted ? "" : "Keine Änderung. Bitte PLZ, Preis, Menge und Online-Modus prüfen.");
    } finally {
      toggle.onclick = () => show(panel.hidden);
      show(true);
    }
  }

  try {
    const saved = JSON.parse(sessionStorage.getItem(key));
    if (saved && validate(saved.plan) && integer(saved.expires, Date.now() + 1, Date.now() + ttl) &&
        integer(saved.done, 0, saved.plan.items.length) && typeof saved.attempted === "boolean") {
      state = saved;
      expire();
    } else if (saved) sessionStorage.removeItem(key);
  } catch { /* No stored plan. */ }
  render();
  show(!!state);
})();
