'use strict'
const $ = (s) => document.querySelector(s),
  $$ = (s) => [...document.querySelectorAll(s)]
const modal = $('#modal'),
  root = $('#app')
let username = '',
  D,
  page = location.hash.slice(1) || 'list',
  tabSort = 'manual',
  filter = '',
  trip = false,
  polling,
  snackTimer
const pageNames = {
  list: ['shopping-basket', 'Einkauf'],
  delivery: ['shopping-cart', 'Lieferung'],
  sales: ['tags', 'Aktionen'],
  coach: ['piggy-bank', 'Coach'],
  history: ['chart-no-axes-combined', 'Verlauf'],
  docs: ['receipt-text', 'Belege'],
}
const titles = { sample: 'Wocheneinkauf', own: 'Meine Liste', orbit: 'Orbit-Liste' }
const entities = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }
const e = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => entities[c])
const ic = (name, cl = '') =>
  `<svg aria-hidden="true" class="${cl}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">${icons[name] || icons.circle}</svg>`
const money = (n) => (n == null ? '–' : 'CHF ' + (n / 100).toFixed(2))
const qty = (r) => e(r.quantity) + ' ' + e(r.unit === 'Stk' ? 'Stk.' : r.unit)
const date = (d, time = false) =>
  d
    ? new Date(d.length === 10 ? d + 'T12:00:00+01:00' : d).toLocaleString('de-CH', {
        timeZone: 'Europe/Zurich',
        day: '2-digit',
        month: '2-digit',
        year: 'numeric',
        ...(time ? { hour: '2-digit', minute: '2-digit' } : {}),
      })
    : '–'
const label = (s) => e(D.shops[s])
const logo = (s) =>
  `<img class="logo" alt="" src="/static/shops/${s}.${['lidl', 'ottos'].includes(s) ? 'svg' : 'png'}">`
const shop = (s) =>
  `<span class="shop" title="${label(s)}" aria-label="${label(s)}">${logo(s)}<span>${label(s)}</span></span>`
const sq = (key, icon, title, cl = 'ghost') =>
  `<button type="button" data-do="${key}" class="square ${cl}" aria-label="${title}" title="${title}">${ic(icon)}</button>`
const btn = (key, icon, text, cl = '') =>
  `<button type="button" data-do="${key}" class="btn ${cl}">${icon ? ic(icon) : ''}${text}</button>`
const note = (t) => `<div class="note">${ic('info')}<span>${t}</span></div>`
const empty = (text, desc = '', action = '') =>
  `<div class="empty">${ic('shopping-basket')}<h3>${text}</h3><p>${desc}</p>${action}</div>`
const searchField = (id, ph, v = '') =>
  `<div class="search">${ic('search')}<input id="${id}" type="search" placeholder="${ph}" aria-label="${ph}" value="${e(v)}" maxlength="120" autocomplete="off"></div>`
const field = (name, title, value = '', type = 'text', extra = '') =>
  `<label>${title}<input name="${name}" type="${type}" value="${e(value)}" ${extra}></label>`
const select = (name, options, value, extra = '') =>
  `<select name="${name}" ${extra}>${Object.entries(options)
    .map(([k, text]) => `<option value="${e(k)}" ${k == value ? 'selected' : ''}>${e(text)}</option>`)
    .join('')}</select>`
const unit = (val = 'Stk') =>
  select('unit', { Stk: 'Stück', kg: 'kg', g: 'g', l: 'l', dl: 'dl', cl: 'cl', ml: 'ml' }, val)
const quantity = (n = 1) =>
  field('quantity', 'Menge', n, 'number', 'required min="0.001" max="100000" step="any" inputmode="decimal"')
const submit = (text, icon = 'check') =>
  `<button type="submit" class="btn primary full">${ic(icon)}${text}</button>`
const thumb = (o, name) =>
  `<span class="thumb">${ic('shopping-bag')}${o?.image ? `<img loading="lazy" src="/api/image/${o.id}" alt="${e(name || o.name)}">` : ''}</span>`
const promo = (o) =>
  o?.promo
    ? `<span class="pill promo">${o.regular ? '−' + Math.round(100 * (1 - o.cents / o.regular)) + ' %' : 'Aktion'}</span>`
    : ''
const source = (o) =>
  o.url?.startsWith('https://')
    ? `<a href="${e(o.url)}" rel="noopener noreferrer" target="_blank">${e(new URL(o.url).hostname.replace('www.', ''))} ${ic('arrow-up-right')}</a>`
    : o.source === 'receipt'
      ? 'Kassenbon'
      : 'Prospekt'
const rowById = (id) => D.plan.rows.find((r) => r.id == id)
const params = (o) => new URLSearchParams({ name: o.name, quantity: o.quantity, unit: o.unit })
function submitOnce(form, save) {
  form.onsubmit = async (event) => {
    event.preventDefault()
    const button = form.querySelector('[type=submit]')
    if (button.disabled) return
    button.disabled = true
    try {
      await save(event)
    } catch (err) {
      if (form.isConnected) toast(err.message)
    } finally {
      button.disabled = false
    }
  }
}
function toast(msg) {
  const el = modal.open ? $('#modal .error') : $('#snack')
  if (!el) return
  el.textContent = msg
  if (modal.open) {
    el.scrollIntoView({ block: 'nearest' })
    return
  }
  clearTimeout(snackTimer)
  snackTimer = setTimeout(() => (el.textContent = ''), 4000)
}
function show(title, content, wide = false) {
  modal.className = wide ? 'wide' : ''
  modal.innerHTML = `<div class="modal-head spread"><h2 id="modal-title">${e(title)}</h2>${sq('close', 'x', 'Schliessen')}</div><div class="modal-content"><div class="error" role="alert"></div>${content}</div>`
  if (!modal.open) modal.showModal()
  modal.scrollTop = 0
}
modal.onclick = (event) => {
  if (event.target === modal) {
    const b = modal.getBoundingClientRect()
    if (
      event.clientX < b.left ||
      event.clientX > b.right ||
      event.clientY < b.top ||
      event.clientY > b.bottom
    )
      modal.close()
  }
}
document.addEventListener(
  'error',
  (ev) => {
    if (ev.target.tagName === 'IMG') ev.target.hidden = true
  },
  true,
)
async function api(path, method = 'GET', body) {
  const opts = { method, headers: { 'X-Rappen': '1' }, keepalive: path.includes('/tick?') }
  if (body instanceof FormData) opts.body = body
  else if (body !== undefined) {
    opts.headers['Content-Type'] = 'application/json'
    opts.body = JSON.stringify(body)
  }
  const r = await fetch('/api/' + path, opts).catch(() => {
    throw Error('Bitte die Verbindung prüfen und erneut versuchen.')
  })
  if (r.status === 401 && path !== 'login') {
    clearTimeout(polling)
    location.reload()
    throw Error('Bitte erneut anmelden.')
  }
  if (!r.ok) {
    const j = await r.json().catch(() => ({}))
    throw Error(typeof j.detail === 'string' ? j.detail : 'Eingaben oder Verbindung prüfen.')
  }
  return r.json()
}
// Keep the most recent local edit if a refresh overlaps a sequence of taps.
let currentRefresh
const pendingTicks = new Map()
async function reload(keepSales = false) {
  const edits = new Map(pendingTicks)
  currentRefresh = edits
  const data = await api('state')
  if (edits !== currentRefresh) return
  currentRefresh = null
  for (const row of data.plan.rows) {
    const edit = edits.get(String(row.id))
    if (edit) row.done = Number(edit.wanted)
  }
  D = data
  if (!keepSales || page !== 'sales') render()
  clearTimeout(polling)
  if (D.running.length) polling = setTimeout(pollRefresh, 4000)
}
// Background updates should not erase a selected file or interrupt a form.
async function pollRefresh() {
  if (
    modal.open ||
    (page === 'delivery' && document.querySelector('#deliveryForm')) ||
    page === 'coach' ||
    (page === 'docs' && document.querySelector('#upload [name=file]')?.files?.length) ||
    ['INPUT', 'SELECT', 'TEXTAREA'].includes(document.activeElement?.tagName)
  ) {
    polling = setTimeout(pollRefresh, 4000)
    return
  }
  try {
    await reload()
  } catch (err) {
    toast(err.message)
  }
}
async function saveConfig(change) {
  await api('settings', 'PUT', { ...D.prefs, ...change })
  await reload()
}
function go(where) {
  modal.close()
  if (page === where) {
    trip = false
    render()
    window.scrollTo(0, 0)
  } else location.hash = where
}
window.onhashchange = () => {
  page = location.hash.slice(1) || 'list'
  trip = false
  modal.close()
  render()
  window.scrollTo(0, 0)
}
function render() {
  if (!D) return
  if (!pageNames[page]) page = 'list'
  document.title = pageNames[page][1] + ' · Rappen'
  $('#top').innerHTML =
    `<div class="container bar"><button class="brand" data-do="nav:list"><img src="/static/icon.svg" alt="">Rappen</button><nav aria-label="Hauptmenü">${Object.entries(
      pageNames,
    )
      .map(
        ([id, [icon, title]]) =>
          `<button data-do="nav:${id}" class="${page === id ? 'active' : ''}" ${page === id ? 'aria-current="page"' : ''}>${ic(icon)}${title}</button>`,
      )
      .join(
        '',
      )}</nav><div class="row tools">${btn('orbit', 'orbit', `<span>Orbit ${D.orbit.connected ? 'verbunden' : 'verbinden'}</span>`, 'orbit')}${sq('settings', 'settings', 'Einstellungen', '')}</div></div>`
  if (page === 'list') {
    renderList()
    autoResolve()
  }
  if (page === 'delivery') deliveryView.render().catch((err) => toast(err.message))
  else deliveryView.stop()
  if (page === 'sales') salesPage()
  if (page === 'history') historyPage()
  if (page === 'coach') coachView.render().catch((err) => toast(err.message))
  if (page === 'docs') documentsPage()
}
function latest() {
  const d = D.sources
    .map((s) => s.success)
    .filter(Boolean)
    .sort()
    .pop()
  return d ? (d.slice(0, 10) === D.date ? 'Heute' : date(d)) + ', ' + d.slice(11, 16) : 'Noch kein Abruf'
}
function refreshBtn() {
  return `<button class="refresh" data-do="refresh" aria-label="Preise aktualisieren" title="Preise aktualisieren">${ic('refresh-cw', D.running.length ? 'spin' : '')}<span>${D.running.length ? 'Preise werden geprüft' : latest()}</span></button>`
}
function plus() {
  const orbit = D.prefs.active === 'orbit'
  return `<button class="btn primary plus" aria-label="${orbit ? 'Orbit synchronisieren' : 'Artikel hinzufügen'}" data-do="${orbit ? 'sync' : 'add'}">${ic(orbit ? 'refresh-ccw' : 'plus')}<span class="action-label">${orbit ? 'Orbit synchronisieren' : 'Artikel hinzufügen'}</span></button>`
}
function hero() {
  const p = D.plan,
    partial = p.count < p.rows.length
  const text =
    p.premium > 0
      ? 'Mit Vorlieben · ' + money(p.premium) + ' über dem Tiefstpreis'
      : p.saved > 0
        ? `<span class="pill">${ic('trending-down')}${money(p.saved)} gespart</span><span>gegenüber ${label(p.baseline.shop)} allein</span>`
        : partial
          ? `<button class="plain" data-do="singles">${p.count} von ${p.rows.length} Artikeln mit Preis ${ic('chevron-right')}</button>`
          : !p.rows.length
            ? 'Füge deinen ersten Artikel hinzu.'
            : p.baseline
              ? 'Günstigster vollständiger Einkauf'
              : 'Kein Einzelladen mit allen Preisen'
  return `<section class="hero"><h2>${ic('wallet')}${partial ? 'Zwischensumme' : 'Optimierter Einkauf'}</h2><div class="sum"><span class="currency">CHF</span> ${(p.total / 100).toFixed(2)}</div><div class="saving">${text}</div></section>`
}
function route() {
  const p = D.plan
  return `<section class="card pad route">
 <div class="spread panel-title"><h2>Einkaufsplan</h2>${sq('settings', 'sliders-horizontal', 'Einkaufsplan anpassen')}</div>
 <div class="segment" aria-label="Maximale Anzahl Läden">${[1, 2, 6].map((n) => `<button class="${p.limit === n ? 'on' : ''}" aria-pressed="${p.limit === n}" data-do="limit:${n}">${n === 1 ? '1 Laden' : n === 2 ? '2 Läden' : 'Alle'}</button>`).join('')}</div>
 ${
   p.groups.length
     ? `<div class="route-stops">${p.groups
         .sort((a, b) => b.total - a.total)
         .map(
           (g) =>
             `<button class="stop" data-do="store:${g.shop}">${logo(g.shop)}<span class="grow">${label(g.shop)}<small class="subline">${g.count} Artikel</small></span><span class="money">${money(g.total)}</span></button>`,
         )
         .join('')}</div>`
     : '<p class="small">Noch keine aktuellen Preise für deine Liste.</p>'
 }
 ${p.fee ? `<div class="spread small">Zusatzkosten<span>+ ${money(p.fee)}</span></div>` : ''}
 <button class="spread rule total" data-do="singles">${p.count < p.rows.length ? 'Teilbetrag' : 'Gesamt'}<span class="money">${money(p.total)}</span></button>
 <button data-do="trip" class="btn primary full" ${!p.rows.length ? 'disabled' : ''}>Einkauf starten ${ic('arrow-right')}</button>
 </section>`
}
function sourcesCard() {
  return `<section class="pad card sources">
 <div class="spread panel-title"><h3>Preisquellen</h3>${sq('sources', 'info', 'Status der Preisquellen')}</div>
 <div class="shopgrid">${['migros', 'coop', 'lidl', 'aldi', 'denner', 'ottos']
   .map((s) => {
     const r = D.sources.find((v) => v.shop === s)
     return `<button data-do="sources">${shop(s)}<i title="${r.available} aktuelle Preise" class="dot ${r.error || !r.available ? 'off' : ''}"></i></button>`
   })
   .join(
     '',
   )}</div><button class="plain mt" data-do="singles">Läden vergleichen ${ic('arrow-right')}</button></section>`
}
function entry(r, inTrip = false) {
  const o = r.best,
    alt = r.alternatives[0]
  return `<div class="entry ${r.done ? 'done' : ''}"><button data-do="tick:${r.id}" role="checkbox" aria-checked="${!!r.done}" aria-label="${e(r.name)} abhaken" class="tick ${r.done ? 'checked' : ''}">${r.done ? ic('check') : ''}</button>
 <button class="entrybody" data-do="detail:${r.id}">${thumb(o || alt, r.name)}
 <span><span class="item-name">${e(r.name)}</span><small>${qty(r)}${o?.match === 'Sparregel' ? ' · Sparregel' : ''}${inTrip && o ? ` · ${o.packs} × ${qty(o)}<br>${e(o.name)}` : !o ? (alt ? ' · Weitere Läden' : r.past ? ' · Historisch ' + money(r.past.total) : ' · Ohne Preis') : ''}</small></span>
 ${inTrip ? '' : o ? shop(o.shop) : '<span></span>'}
 <span class="money">${money(o?.total)}${o?.promo ? '<br>' + promo(o) : ''}</span>${ic('chevron-right', 'next')}</button></div>`
}
function rows() {
  const list = D.plan.rows.filter((r) => r.name.toLowerCase().includes(filter.toLowerCase()))
  const sort = {
    name: (a, b) => a.name.localeCompare(b.name, 'de'),
    price: (a, b) => (b.best?.total || 0) - (a.best?.total || 0),
    shop: (a, b) => (a.best?.shop || 'z').localeCompare(b.best?.shop || 'z'),
    manual: (a, b) => a.id - b.id,
  }
  return (
    list
      .sort((a, b) => a.done - b.done || sort[tabSort](a, b))
      .map((r) => entry(r))
      .join('') ||
    empty(
      filter ? 'Keine passenden Artikel' : 'Deine Liste ist leer',
      D.prefs.active === 'orbit' ? 'Offene Einträge aus Orbit erscheinen hier.' : '',
      filter
        ? ''
        : btn(
            D.prefs.active === 'orbit' ? 'sync' : 'add',
            'plus',
            D.prefs.active === 'orbit' ? 'Orbit aktualisieren' : 'Artikel hinzufügen',
            'soft',
          ),
    )
  )
}
// A saved list is processed in the background. Typing never triggers a paid request.
let smartKey = '',
  smartNotice = '',
  smartReprice = false,
  smartSeq = 0
function autoResolve() {
  if (!D.smart.enabled) {
    smartKey = ''
    smartNotice = ''
    smartReprice = false
    smartSeq++
    return
  }
  if (page !== 'list' || trip) return
  const names = D.plan.rows.filter((r) => !r.done).map((r) => r.name)
  if (!names.length) return
  const key = JSON.stringify([D.prefs.active, D.smart.model, names, D.sources.map((s) => s.success)])
  const display = (msg) => {
    smartNotice = msg
    if ($('#smartStatus')) $('#smartStatus').textContent = msg
  }
  if (key === smartKey) return
  smartKey = key
  const seq = ++smartSeq
  display('KI prüft passende Produkte …')
  api('resolve', 'POST', {})
    .then(async (info) => {
      if (seq !== smartSeq) return
      if (info.status === 'fallback') return display('KI nicht erreichbar · lokale Treffer')
      if (info.status === 'off') return display('KI-Suche ausgeschaltet')
      display(
        info.count +
          (info.count === 1 ? ' Suchbegriff geprüft' : ' Suchbegriffe geprüft') +
          (info.embedded ? ' · mit Ähnlichkeitssuche' : '') +
          (names.length > 40 ? ' · maximal 40' : ''),
      )
      // A result can arrive while a different view is open. Reprice on return
      // without resetting that view or losing edits in progress.
      if (page !== 'list' || trip) {
        smartKey = ''
        smartReprice = true
        return
      }
      if (info.status === 'cached' && !smartReprice) return
      smartReprice = false
      const item = $('#detailRow')
      await reload()
      const row = item && rowById(item.dataset.row)
      if (row && item.isConnected && modal.open) await detail(row)
    })
    .catch(() => {
      if (seq === smartSeq) display('KI-Abfrage unterbrochen · lokale Treffer')
    })
}
function evidence(o) {
  if (!o.match) return ''
  const lines = [
    o.match + ' · ' + (o.confidence === 'prüfen' ? 'Bitte prüfen' : 'Trefferqualität ' + o.confidence),
    ...(o.reasons || []).filter((r) => r !== o.match),
  ]
  if (o.over_budget) lines.push('Über deiner Preisgrenze')
  if (o.premium) lines.push('Aufpreis ' + money(o.premium))
  if (o.per_wash) lines.push(money(o.per_wash) + ' pro Waschgang')
  return '<small class="subline match-note">' + lines.map(e).join(' · ') + '</small>'
}
function renderList() {
  if (trip) return renderTrip()
  const k = D.prefs.active,
    n = D.plan.rows.length
  root.innerHTML = `<div class="spread heading"><div class="row"><h1><button data-do="lists">${titles[k]} ${ic('chevron-down')}</button></h1>${k === 'sample' ? '<button data-do="lists" class="pill">Beispielliste</button>' : ''}</div><div class="row">${refreshBtn()}${plus()}</div></div>
 <div class="layout"><div class="column">${hero()}
 ${D.smart.enabled ? `<section class="smart-bar row card">${ic('sparkles')}<button class="grow text-left" data-do="household"><strong>KI-Produktsuche</strong><small id="smartStatus" aria-live="polite">${e(smartNotice || D.smart.model)}</small></button>${sq('smartRefresh', 'refresh-cw', 'Produktsuche prüfen')}</section>` : D.smart.requested ? note('KI-Modell nicht verfügbar. Prüfe die Haushaltseinstellungen.') : ''}
 <section class="card article-card"><div class="section-head spread"><div class="row"><h2>Einkaufsliste</h2><span class="count">${n}</span></div><div class="row">${sq('filter', 'search', 'Liste durchsuchen')}<div class="vert"></div><button class="order" aria-label="Sortieren" data-do="sort">${ic('arrow-down-up')}Sortieren ${ic('chevron-down')}</button></div></div>
 <div class="pad ${filter ? '' : 'hidden'}" id="listSearch">${searchField('searchList', 'Liste durchsuchen', filter)}</div>
 <div id="rows">${rows()}</div></section></div>
 <aside class="column">${route()}${sourcesCard()}${note('Onlinepreise können je nach Filiale abweichen. Tippe auf einen Artikel, um Packung und Quelle zu prüfen.')}</aside></div>`
  $('#searchList').oninput = (ev) => {
    filter = ev.target.value
    $('#rows').innerHTML = rows()
  }
}
function showTick(id, checked) {
  const row = rowById(id)
  if (!row) return
  row.done = Number(checked)
  if (page !== 'list') return
  const button = $(`[data-do="tick:${id}"]`)
  if (!button) return
  button.classList.toggle('checked', checked)
  button.setAttribute('aria-checked', String(checked))
  button.innerHTML = checked ? ic('check') : ''
  button.closest('.entry').classList.toggle('done', checked)
  if (trip) {
    const rows = D.plan.rows,
      done = rows.filter((r) => r.done).length
    $('.trip-totals b').textContent = done + ' von ' + rows.length + ' erledigt'
    $('.trip-totals .track span').style.width = (100 * done) / rows.length + '%'
  }
}
// Only one write per item in flight. A second tap can undo the first immediately.
async function toggleItem(id) {
  const checked = !!rowById(id).done
  showTick(id, !checked)
  const active = pendingTicks.get(id)
  if (active) {
    active.wanted = !checked
    return
  }
  const edit = { confirmed: checked, wanted: !checked }
  pendingTicks.set(id, edit)
  currentRefresh?.set(id, edit)
  try {
    while (edit.confirmed !== edit.wanted) {
      const next = edit.wanted
      await api('items/' + id + '/tick?done=' + next, 'POST')
      edit.confirmed = next
    }
  } catch (err) {
    edit.wanted = edit.confirmed
    showTick(id, edit.confirmed)
    toast('Häkchen nicht gespeichert. ' + err.message)
  } finally {
    pendingTicks.delete(id)
  }
}
function renderTrip() {
  const p = D.plan,
    done = p.rows.filter((r) => r.done).length
  root.innerHTML = `<div class="spread heading"><h1>Beim Einkaufen</h1>${btn('trip', 'check', 'Beenden')}</div><div class="trip-totals stack"><div class="spread"><b>${done} von ${p.rows.length} erledigt</b><b>${money(p.total)}</b></div><div class="track best"><span style="width:${(100 * done) / (p.rows.length || 1)}%"></span></div></div>
 <div class="stack trip mt">${[...p.groups, { shop: null }]
   .map((g) => {
     const list = p.rows.filter((r) => (r.best?.shop || null) === g.shop)
     return list.length
       ? `<section class="card"><div class="section-head spread"><h2 class="row">${g.shop ? logo(g.shop) + label(g.shop) : 'Ohne Laden'}</h2>${money(g.total)}</div>${list.map((r) => entry(r, true)).join('')}</section>`
       : ''
   })
   .join(
     '',
   )}${note('Häkchen bleiben auf deinem Gerät bzw. Rappen-Server gespeichert. Die Preise gelten für die gesamte Liste.')}</div>`
}

function choices(title, options, value, key) {
  show(
    title,
    Object.entries(options)
      .map(
        ([k, v]) =>
          `<button class="choice ${value === k ? 'on' : ''}" data-do="${key}:${k}"><span class="grow">${v}</span>${value === k ? ic('check') : ic('chevron-right')}</button>`,
      )
      .join(''),
  )
}
function lists() {
  const options = {}
  for (const [k, name] of Object.entries(titles))
    options[k] =
      name +
      `<small class="subline">${k === 'sample' ? 'Beispielliste · ' : k === 'orbit' && !D.orbit.connected ? 'Verbindung einrichten · ' : ''}${D.counts[k] || 0} Artikel</small>`
  choices('Liste wählen', options, D.prefs.active, 'list')
  modal
    .querySelector('.modal-content')
    .insertAdjacentHTML(
      'beforeend',
      `<div class="mt">${btn('reset', 'rotate-ccw', 'Beispielliste zurücksetzen', 'full')}</div>`,
    )
}
function editArticle(r = {}) {
  show(
    r.id ? 'Artikel bearbeiten' : 'Artikel hinzufügen',
    `<form id="article" class="stack">
 ${field('name', 'Artikel', r.name, 'text', 'required placeholder="z. B. Vollmilch" maxlength="120" autocomplete="off"')}
 <div class="row"><div class="grow">${quantity(r.quantity)}</div><label class="grow">Einheit ${unit(r.unit)}</label></div>
 <div class="small">Stück zählt einzelne Einheiten oder ganze Packungen. Für genaue Vergleiche die benötigte Menge in g, kg oder l angeben.</div>
 ${submit(r.id ? 'Änderungen speichern' : 'Hinzufügen', r.id ? 'check' : 'plus')}
 ${r.id ? btn('remove:' + r.id, 'trash', 'Artikel entfernen', 'danger') : ''}
 <div id="suggest"></div></form>`,
  )
  const form = $('#article')
  form.elements.name.focus()
  submitOnce(form, async (ev) => {
    const values = Object.fromEntries(new FormData(form))
    const data = await api('items' + (r.id ? '/' + r.id : ''), r.id ? 'PUT' : 'POST', values)
    if (form.isConnected) modal.close()
    await reload()
    const article = rowById(data.id || r.id)
    if (!article || modal.open || page !== 'list') return
    if (!article.alternatives.length && !D.smart.enabled) {
      await detail(article)
    } else toast('Artikel gespeichert.')
  })
  let suggestions = []
  form.elements.name.oninput = delay(async () => {
    const q = form.elements.name.value.trim()
    if (!form.isConnected || !modal.open) return
    try {
      const result = q.length > 1 ? (await api('search?take=5&q=' + encodeURIComponent(q))).results : []
      if (!form.isConnected || !modal.open || q !== form.elements.name.value.trim()) return
      suggestions = result
    } catch {
      // Suggestions are optional. The user can still enter a product manually.
      return
    }
    $('#suggest').innerHTML = suggestions.length
      ? '<h4>Im Sortiment</h4>' +
        suggestions
          .map(
            (o, i) =>
              `<button type="button" class="hit" data-suggest="${i}">${thumb(o)}<span class="grow">${e(o.name)}<small class="subline">${label(o.shop)} · ${qty(o)}</small></span>${money(o.cents)}</button>`,
          )
          .join('')
      : ''
  }, 280)
  $('#suggest').onclick = (ev) => {
    const button = ev.target.closest('[data-suggest]')
    if (!button) return
    const o = suggestions[button.dataset.suggest]
    form.elements.name.value = o.name.slice(0, 120)
    form.elements.unit.value = o.unit
    form.elements.quantity.value = o.quantity
    $('#suggest').innerHTML = ''
  }
}
function settings() {
  const p = D.prefs
  show(
    'Einstellungen',
    `<form id="prefs" class="stack"><h3>Deine Läden</h3><div class="shopgrid" style="margin:0">
 ${Object.keys(D.shops)
   .map(
     (k) =>
       `<label class="row"><input name="shops" type="checkbox" value="${k}" ${p.enabled.includes(k) ? 'checked' : ''}>${shop(k)}</label>`,
   )
   .join('')}</div>
 ${field('fee', 'Kosten pro zusätzlichem Laden (CHF)', (p.fee / 100).toFixed(2), 'number', 'min="0" max="50" step="0.01" required inputmode="decimal"')}
 <p class="small">Der Plan deckt möglichst viele Artikel ab. Unter gleich vollständigen Plänen gewinnt der günstigste inklusive Zusatzkosten.</p>
 ${submit('Speichern')}<div class="rule">
 <button type="button" data-do="household" class="choice">${ic('sparkles')}<span class="grow">Produktsuche &amp; Haushalt</span><small>${D.smart.enabled ? 'KI aktiv' : 'Vorlieben'}</small>${ic('chevron-right')}</button>
 <h4>Verbindungen</h4>
 <button type="button" data-do="orbit" class="choice">${ic('orbit')}<span class="grow">Orbit</span><small>${D.orbit.connected ? 'Verbunden' : 'Verbinden'}</small>${ic('chevron-right')}</button>
 <button type="button" data-do="sources" class="choice">${ic('refresh-cw')}<span class="grow">Preisabruf</span><small>Alle ${D.interval} Stunden</small>${ic('chevron-right')}</button>
 <div class="choice">${ic('server')}<span class="grow">MCP-Server</span><small>${D.mcp ? 'HTTP + stdio' : 'Lokal · stdio'}</small></div>
 <div class="choice">${ic('scan-text')}<span class="grow">Texterkennung</span><small>${D.ai ? 'OCR + Ollama eingerichtet' : 'Lokale OCR'}</small></div></div>
 ${note('Rappen sendet offene Artikelnamen als Suchbegriffe an Coop und Migros. Belege bleiben auf dem Rappen-Server.')}
 <div class="spread rule"><span class="row">${ic('user')} <strong>${e(username)}</strong></span>${btn('logout', 'unplug', 'Abmelden')}</div></form>`,
  )
  submitOnce($('#prefs'), async (ev) => {
    const form = new FormData(ev.target),
      enabled = form.getAll('shops')
    if (!enabled.length) return toast('Wähle mindestens einen Laden.')
    await saveConfig({ fee: Math.round(Number(form.get('fee')) * 100), enabled })
    modal.close()
  })
}
function sources() {
  show(
    'Preisquellen',
    `<p class="small">Automatischer Abruf alle ${D.interval} Stunden, solange der Server läuft. Gezählt werden aktuell verwendbare Preise ohne Zusatzbedingungen.</p>${D.sources.map((x) => `<div class="logo-row">${logo(x.shop)}<div class="grow"><b>${label(x.shop)}</b><small>${D.running.includes(x.shop) ? 'Abruf läuft …' : x.success ? date(x.success, true) : 'Noch kein Abruf'}</small>${x.error ? `<small class="danger">${e(x.error)}</small>` : ''}</div><b>${x.available} Preise</b></div>`).join('')}
 <div class="stack mt">${note('Es werden ausgewählte Sortimente und Aktionen abgerufen. Coop und Migros suchen auch nach offenen Artikeln. Undatierte Aktionen gelten nur am Erfassungstag, reguläre Preise maximal drei Kalendertage.')}${btn('refresh', 'refresh-cw', 'Preise aktualisieren', 'primary')}</div>`,
  )
}
function singles() {
  const p = D.plan
  show(
    'Läden vergleichen',
    `<p class="small">Kosten der gesamten Liste in einem Laden. Teilbeträge enthalten ausschliesslich Artikel mit passendem Preis.</p><div class="mt">
 ${p.singles.map((r) => `<div class="logo-row">${logo(r.shop)}<span class="grow"><b>${label(r.shop)}</b><small>${r.count} von ${p.rows.length} Artikeln</small></span><b class="money">${r.count ? money(r.total) : '–'}${r.count && r.count < p.rows.length ? '<small>Teilbetrag</small>' : ''}</b></div>`).join('')}</div>
 <div class="inset mt spread"><strong>Dein Plan · ${p.count}/${p.rows.length}</strong><strong>${money(p.total)}</strong></div>`,
  )
}
function orbit() {
  const o = D.orbit
  show(
    'Orbit',
    `<div class="stack">
 <h3>${o.connected ? 'Deine Orbit-Liste' : 'Einkaufsliste aus Orbit'}</h3>
 <p>Rappen liest alle offenen Artikel aus den freigegebenen Listen und aktualisiert sie etwa alle 15 Minuten. Häkchen bleiben in Rappen. Artikel bearbeitest du in Orbit.</p>
 ${o.last ? `<div class="inset">${o.count} offene Artikel · ${date(o.last, true)}</div>` : ''}
 ${o.error ? `<div class="danger">${e(o.error)}</div>` : ''}
 ${note('Bei Preisabfragen werden die offenen Artikelnamen an Migros und Coop übermittelt. Die Verbindung benötigt nur Leserechte.')}
 ${o.connected ? btn('sync', 'refresh-cw', 'Liste synchronisieren', 'primary') + btn('disconnect', 'unplug', 'Lokal trennen', 'danger') : ''}
 ${btn('connect', 'orbit', o.connected ? 'Erneut anmelden' : 'Mit Orbit verbinden', o.connected ? '' : 'primary')}</div>`,
  )
}
function storeDetail(s) {
  show(
    label(s),
    `<div>${D.plan.rows
      .filter((r) => r.best?.shop === s)
      .map(
        (r) =>
          `<button class="hit" data-do="detail:${r.id}">${thumb(r.best)}<span class="grow">${e(r.name)}<small class="subline">${r.best.packs} × ${qty(r.best)}<br>${e(r.best.name)}</small></span>${money(r.best.total)}</button>`,
      )
      .join('')}</div>`,
  )
}
function priceLine(o, chosen, remember = false) {
  return `<div class="logo-row">${logo(o.shop)}<div class="grow"><b>${label(o.shop)}</b> ${chosen ? '<span class="pill good">Im Plan</span>' : promo(o)}
 <small>${e(o.name)} · ${o.packs} × ${qty(o)}<br>${money(o.cents)} pro Packung · ${money(o.per)}/${o.base}</small>
 ${o.condition ? `<small class="danger">${e(o.condition)}</small>` : ''}
 <small>${source(o)} · ${o.valid_to ? 'bis ' + date(o.valid_to) : date(o.observed)}</small>
 ${evidence(o)}${remember && o.status === 'current' && o.match !== 'Gemerkt' ? btn('remember:' + o.id, 'bookmark', o.confidence === 'prüfen' ? 'Ersatz merken' : 'Merken', 'soft remember') : ''}</div>
 <b class="money">${money(o.total)}</b></div>`
}
async function detail(r) {
  const result = await api('compare?' + params(r))
  const unique = new Map(),
    more = []
  for (const o of result.offers)
    if (!unique.has(o.shop) && !o.condition) unique.set(o.shop, o)
    else more.push(o)
  const best = result.history.best
  show(
    r.name,
    `<div class="stack" id="detailRow" data-row="${r.id}">
 <div class="row">${thumb(r.best || result.offers[0])}<div class="grow"><b>${qty(r)} benötigt</b><small class="subline">${unique.size} von 6 Läden mit Preis</small></div>${D.prefs.active !== 'orbit' ? sq('edit:' + r.id, 'pencil', 'Bearbeiten', '') : ''}</div>
 ${['g', 'kg', 'l', 'ml', 'cl', 'dl', 'Stk'].includes(r.unit) ? btn('lookup:' + r.id, 'search', 'Live bei Coop & Migros suchen', 'soft') + '<small id="liveInfo"></small>' : ''}
 ${D.smart.enabled ? btn('smartQuery:' + r.id, 'sparkles', 'Mit KI prüfen', 'soft') : ''}
 ${result.hints.length && !result.offers.some((o) => result.hints.includes(o.name)) ? note('Zuletzt bevorzugt · ' + e(result.hints[0]) + '. Derzeit ohne passendes Angebot.') : ''}
 ${result.offers.some((o) => o.over_budget) ? note('Ein Wunschprodukt liegt mehr als ' + D.smart.max_premium + ' % über dem günstigsten Treffer. Rappen bevorzugt dafür eine günstigere Alternative.') : ''}
 <div><h3>Aktuelle Preise</h3>${unique.size ? [...unique.values()].map((o) => priceLine(o, r.best?.id === o.id, true)).join('') : '<p class="mt">Kein vergleichbarer Preis gefunden.</p>'}</div>
 ${more.length ? `<details><summary>Weitere Angebote und Bedingungen (${more.length})</summary>${more.map((o) => priceLine(o, false, true)).join('')}</details>` : ''}
 ${result.suggestions.length ? `<section><h3>Mögliche Ersatzprodukte</h3><p class="small">Erst nach deiner Bestätigung können diese Produkte in den Einkaufsplan kommen. Prüfe Sorte und Zutaten.</p>${result.suggestions.map((o) => priceLine(o, false, true)).join('')}</section>` : ''}
 <button class="inset spread text-left" data-do="history:${r.id}"><span>${best ? `Tiefstpreis · ${money(best.total)} bei ${label(best.shop)}<small class="subline">${date(best.observed)} · letzte 90 Tage</small>` : 'Preisverlauf öffnen'}</span>${ic('chevron-right')}</button>
 ${note('Preise für ganze Packungen. Die günstigste Einzelposition kann vom Plan abweichen, wenn du die Anzahl Läden begrenzt.')}
 </div>`,
    true,
  )
}
function delay(fn, ms = 300) {
  let t
  return (...a) => {
    clearTimeout(t)
    t = setTimeout(() => fn(...a), ms)
  }
}
let sales = { term: '', shop: '', promo: 'yes', offset: 0, items: [] },
  searchSeq = 0
function salesPage() {
  root.innerHTML = `<div class="heading spread"><h1>Aktionen</h1>${refreshBtn()}</div>
 <div class="filter">${searchField('query', 'Produkte durchsuchen', sales.term)}
 ${select('market', { '': 'Alle Läden', ...D.shops }, sales.shop, 'aria-label="Laden"')}
 ${select('type', { yes: 'Nur Aktionen', no: 'Alle Preise' }, sales.promo, 'aria-label="Preise"')}</div>${D.smart.enabled ? btn('smartQuery:', 'sparkles', 'Mit KI prüfen', 'soft') : ''}<div id="products"></div>`
  const query = $('#query')
  const doFind = delay(() => {
    if (query.isConnected) findSales(0)
  }, 180)
  query.oninput = () => {
    sales.term = query.value
    sales.offset = 0
    ++searchSeq
    doFind()
  }
  $('[name=market]').onchange = (ev) => {
    sales.shop = ev.target.value
    findSales(0)
  }
  $('[name=type]').onchange = (ev) => {
    sales.promo = ev.target.value
    findSales(0)
  }
  findSales(sales.offset)
}
async function findSales(offset) {
  const seq = ++searchSeq
  const result = await api(
    'search?' +
      new URLSearchParams({
        q: sales.term,
        shop: sales.shop,
        promo: sales.promo === 'yes',
        skip: offset,
        take: 20,
      }),
  )
  if (!$('#products') || seq !== searchSeq) return
  sales.items = result.results
  sales.offset = offset
  $('#products').innerHTML = result.total
    ? `<div class="spread" style="margin-bottom:15px"><strong>${result.total} Angebote</strong><small>${offset + 1}–${Math.min(offset + 20, result.total)}</small></div>
 <div class="cards">${result.results
   .map(
     (
       o,
       i,
     ) => `<section class="card product"><div class="spread">${shop(o.shop)}${promo(o)}</div>${thumb(o)}<div class="title grow">${e(o.name)}<small class="subline">${qty(o)}</small>${o.match && o.match !== 'Regeln' ? evidence(o) : ''}</div>
 <div class="spread wrap"><div class="money">${money(o.cents)}</div>${o.regular ? `<s>${money(o.regular)}</s>` : ''}</div>
 <small>${o.valid_to ? 'Bis ' + date(o.valid_to) : 'Stand ' + date(o.observed)}${o.condition ? `<br><b class="danger">${e(o.condition)}</b>` : ''}${o.url ? source(o) : ' · Prospekt'}</small>
 ${o.condition ? btn('pick:' + i, 'info', 'Bedingung', 'soft') : btn('pick:' + i, 'plus', 'Zur Liste', 'soft')}</section>`,
   )
   .join('')}</div>
 <div class="row pagination">${offset ? btn('offset:' + (offset - 20), 'chevron-left', 'Zurück') : ''}${offset + 20 < result.total ? btn('offset:' + (offset + 20), 'chevron-right', 'Weiter') : ''}</div>`
    : empty('Keine Treffer', 'Versuche einen anderen Begriff oder zeige alle Preise an.')
}

let historic,
  period = 90,
  seqHistory = 0
function historyPage() {
  const r = historic || D.plan.rows[0] || { name: '', unit: 'kg', quantity: 1 }
  root.innerHTML = `<div class="heading spread"><h1>Preisverlauf</h1></div>
 <div class="layout"><div class="column">
 <form class="card pad stack" id="lookup">
 ${field('name', 'Produkt', r.name, 'text', 'required maxlength="120" placeholder="z. B. Bananen"')}
 <div class="row"><div class="grow">${quantity(r.quantity)}</div><label class="grow">Einheit${unit(r.unit)}</label>
 <label class="grow">Zeitraum${select('days', { 7: '7 Tage', 30: '30 Tage', 90: '90 Tage', 365: '1 Jahr' }, period)}</label></div>
 ${submit('Verlauf anzeigen', 'chart-line')}</form><div id="history"></div></div>
 <aside class="card pad sources"><h3>Aus deiner Liste</h3>
 ${D.plan.rows.map((r) => `<button class="hit" data-do="history:${r.id}">${thumb(r.best)}<span class="grow">${e(r.name)}<small class="subline">${qty(r)}</small></span>${ic('chevron-right')}</button>`).join('') || '<p class="small mt">Die Liste ist leer.</p>'}</aside></div>`
  const form = $('#lookup')
  form.onsubmit = (ev) => {
    ev.preventDefault()
    loadHistory(Object.fromEntries(new FormData(form)))
  }
  if (r.name) loadHistory(Object.fromEntries(new FormData(form)))
}
async function loadHistory(a) {
  historic = a
  period = Number(a.days)
  const seq = ++seqHistory,
    { history: h } = await api('compare?' + new URLSearchParams(a))
  if (!$('#history') || seq !== seqHistory) return
  if (!h.best) {
    $('#history').innerHTML =
      `<section class="card">${empty('Noch keine Preisdaten', 'Andere Einheit wählen oder einen Kassenbon erfassen.', btn('nav:docs', 'receipt-text', 'Zu den Belegen'))}</section>`
    return
  }
  const max = Math.max(...h.shops.map((s) => s.low.total)),
    best = h.best
  const days = [...new Set(h.points.map((p) => p.observed))],
    lows = days.map((d) => Math.min(...h.points.filter((p) => p.observed === d).map((p) => p.total)))
  const range = Math.max(...lows) - Math.min(...lows) || 1
  const xy = lows.map((v, i) => [
    26 + (i * 508) / Math.max(1, lows.length - 1),
    99 - (62 * (v - Math.min(...lows))) / range,
  ])
  const graph =
    days.length > 1
      ? `<figure><svg viewBox="0 0 560 133" class="chart" role="img" aria-label="Niedrigster beobachteter Preis pro Messtag"><path d="M26 37H534M26 68H534M26 99H534" stroke="#e2ebe4" stroke-dasharray="4 4" fill="none"/><polyline points="${xy.join(' ')}" fill="none" stroke="var(--green)" stroke-width="3" stroke-linejoin="round"/>
 ${xy.map(([x, y], i) => `<circle cx="${x}" cy="${y}" r="4" fill="var(--green)"><title>${date(days[i])} · ${money(lows[i])}</title></circle>${lows.length < 8 || i === 0 || i === lows.length - 1 ? `<text x="${x}" y="${y - 12}" font-size="13" text-anchor="middle" fill="var(--ink)">${(lows[i] / 100).toFixed(2)}</text>` : ''}`).join('')}
 <g fill="var(--sub)" font-size="12"><text x="0" y="127">${date(days[0])}</text><text x="560" y="127" text-anchor="end">${date(days.at(-1))}</text></g></svg><figcaption class="small">Tiefstpreis in CHF je Messtag · ${days.length} Messtage</figcaption></figure>`
      : note('Bisher ein Messtag. Ab der zweiten Messung an einem anderen Tag erscheint hier der Verlauf.')
  $('#history').innerHTML = `<div class="card pad stack">
 <h3>${e(a.name)} · ${qty(a)}</h3><div class="inset row">${logo(best.shop)}<div><b class="green">Tiefstpreis ${money(best.total)} bei ${label(best.shop)}</b><small class="subline">${e(best.name)} · ${date(best.observed)} · ${source(best)}</small></div></div>
 ${graph}<h4>Tiefstpreise nach Laden</h4><div class="compare-bars">
 ${h.shops.map((s) => `<div><div class="spread">${shop(s.shop)}<b>${money(s.low.total)}</b></div><div class="track ${s.shop === best.shop ? 'best' : ''}" style="margin:7px 0"><span style="width:${(100 * s.low.total) / max}%"></span></div><small>${date(s.low.observed)} · Ø ${money(s.average)} · ${s.days} ${s.days === 1 ? 'Messtag' : 'Messtage'}</small></div>`).join('')}</div>
 ${note('Pro Laden und Tag zählt die günstigste erfasste Kombination ganzer Packungen. Belege und Aktionen sind enthalten. Bedingte Preise zählen nicht mit.')}
 <details><summary>Alle Tagesbestpreise (${h.points.length})</summary>${h.points
   .slice()
   .reverse()
   .map((o) => priceLine(o, false))
   .join('')}</details></div>`
}
let kind = 'receipt'
function documentsPage() {
  const kinds = { receipt: 'Kassenbon', flyer: 'Prospekt', list: 'Einkaufszettel' }
  root.innerHTML = `<div class="heading spread"><h1>Belege & Listen</h1></div>
 <div class="layout2"><section class="card pad stack">
 <div class="segment upload-tabs">${Object.entries(kinds).map(([k, label]) => `<button aria-pressed="${kind === k}" class="${kind === k ? 'on' : ''}" data-do="kind:${k}">${label}</button>`).join('')}</div>
 <h2>${kind === 'list' ? 'Einkauf planen' : kind === 'receipt' ? 'Kassenbon erfassen' : 'Prospekt auswerten'}</h2>
 <p>${kind === 'list' ? 'Eine Zeile pro Artikel, zum Beispiel «2 × 500 g Spaghetti». Preise holt die App aus dem Katalog.' : kind === 'receipt' ? 'Übernimm bezahlte Preise in den Preisverlauf.' : 'Erfasse befristete Angebote für deinen Preisvergleich.'} Prüfe die erkannten Positionen vor dem Speichern.</p>
 <form id="upload" class="stack">
 <div class="inset stack"><label>Foto, PDF oder Textdatei<input name="file" type="file" required accept="image/jpeg,image/png,image/webp,application/pdf,text/plain"></label>
 <p class="small">Max. 20 MiB · bis zu 8 PDF-Seiten · ${D.ai && kind !== 'list' ? 'OCR und lokale KI' : 'Lokale Texterkennung (OCR)'}</p></div>
 ${submit('Datei auslesen', 'scan-text')}${btn('manual', 'pencil-line', 'Von Hand erfassen')}</form>
 ${note('Die Datei wird auf dem Rappen-Server ausgewertet und nicht archiviert. Bitte Zahlungsdaten und Kundennummern vorher abdecken.')}</section>
 <section class="card pad"><div class="spread wrap"><h2>Gespeicherte Importe</h2>${btn('nav:coach', 'piggy-bank', 'Coach', 'soft')}</div>
 ${D.imports.length ? D.imports.map((b) => `<button class="logo-row" data-do="import:${b.id}">${logo(b.shop)}<span class="grow"><b>${label(b.shop)} · ${b.kind === 'receipt' ? 'Kassenbon' : 'Prospekt'}</b><small>${date(b.observed)} · ${b.count} Artikel</small></span>${ic('chevron-right')}</button>`).join('') : empty('Noch keine Importe', 'Bestätigte Artikel erscheinen hier.')}</section></div>`
  submitOnce($('#upload'), async (ev) => {
    const form = ev.target,
      button = form.querySelector('[type=submit]'),
      file = form.elements.file.files[0],
      original = button.innerHTML
    if (file.size > 20 * 1024 * 1024) return toast('Bitte eine Datei bis 20 MiB wählen.')
    const requestedKind = kind
    button.innerHTML = ic('loader-circle', 'spin') + 'Datei wird gelesen …'
    try {
      const data = await api('extract?kind=' + requestedKind, 'POST', new FormData(form))
      if (form.isConnected && !modal.open && kind === requestedKind && form.elements.file.files[0] === file)
        review(data)
    } finally {
      button.innerHTML = original
    }
  })
}
function importLine(o = {}) {
  return `<section class="import-line" data-regular="${e(o.regular)}" data-original="${e(o.price)}" data-promo="${o.promo ? 'yes' : 'no'}">
 <div style="grid-template-columns:1fr auto">${field('name', 'Artikel', o.name, 'text', 'required maxlength="120"')}${sq('drop', 'trash', 'Zeile entfernen', 'ghost danger')}</div>
 ${o.promo && kind === 'receipt' ? `<small>Rabatt berücksichtigt${o.regular ? ' · vorher ' + money(Math.round(o.regular * 100)) : ''}</small>` : ''}
 ${o.catalogue_label ? '<small>Packung aus dem ALDI-Katalog · bitte prüfen</small>' : ''}
 <div>${quantity(o.quantity)}<label>Einheit${unit(o.unit)}</label>${kind === 'list' ? '' : field('price', 'Total CHF', o.price, 'number', 'required min="0.01" step="0.01" max="10000" inputmode="decimal"')}</div>
 ${kind === 'flyer' ? field('condition', 'Bedingung, z. B. Kundenkarte', o.condition, 'text', 'maxlength="120"') : ''}</section>`
}
function reconcileReceipt() {
  const box = $('#receiptCheck')
  if (!box) return
  const amount = $$('#lines [name=price]').reduce((sum, f) => sum + Math.round(Number(f.value) * 100), 0)
  const printed = Math.round(Number($('#receiptPrinted').value) * 100)
  const difference = printed ? amount - Number(printed) : 0
  const message = difference
    ? `Die Positionen ergeben ${money(Math.abs(difference))} ${difference > 0 ? 'mehr' : 'weniger'}. Prüfe Rabatte und fehlende Zeilen.`
    : ''
  $('#receiptAmounts').textContent = 'Positionen ' + money(amount) + (printed ? ' · Bon ' + money(Number(printed)) : '')
  $('#receiptDifference').textContent = message
  const ack = $('#receiptAck')
  ack.checked = false
  ack.required = Boolean(difference)
  ack.parentElement.hidden = !difference
  box.classList.toggle('mismatch', Boolean(difference))
}
function review(data = {}) {
  const shopping = kind === 'list'
  show(
    shopping ? 'Einkaufszettel prüfen' : 'Positionen prüfen',
    `<form class="stack" id="review" data-kind="${kind}">
 ${data.method ? `<small>Erkennung · ${e(data.method)}</small>` : ''}
 ${(data.warnings || []).map((t) => note(e(t))).join('')}
 ${data.receipt_check?.printed_count ? `<small>Beim Einlesen · ${data.items.length} Positionen · ${data.receipt_check.counted} von ${data.receipt_check.printed_count} Artikeln</small>` : ''}
 ${data.receipt_check?.discount_count ? `<small>Bereits abgezogen · ${data.receipt_check.discount_count} Rabatte über ${money(data.receipt_check.discount_cents)}</small>` : ''}
 ${data.text ? `<details><summary>Erkannten Text ansehen</summary><pre>${e(data.text)}</pre></details>` : ''}
 ${shopping ? note('Nur geprüfte Artikel werden an «Meine Liste» angehängt und diese Liste wird geöffnet. Orbit und Ausgaben bleiben unverändert. Ohne Mengenangabe gilt eine Packung.') : `<div class="row"><label class="grow">Laden${select('shop', { '': 'Auswählen', ...D.shops }, data.shop, 'required')}</label>
 <div class="grow">${field('observed', kind === 'receipt' ? 'Einkaufsdatum' : 'Erfasst am', data.observed || D.date, 'date', `required max="${D.date}"`)}</div></div>
 ${kind === 'flyer' ? `<div class="row"><div class="grow">${field('start', 'Gültig ab', data.valid_from || D.date, 'date', 'required')}</div><div class="grow">${field('end', 'Gültig bis', data.valid_to, 'date', 'required')}</div></div>` : ''}
 ${note('Für jede Zeile Gesamtmenge und Gesamtpreis eintragen. Mehrere Packungen zusammenzählen.')}`}
 <div id="lines">${(data.items?.length ? data.items : [{}]).map((o,i) => importLine({...o, catalogue_label: data.catalogue_rows?.includes(i)})).join('')}</div>
 ${btn('line', 'plus', 'Zeile hinzufügen')}
 ${kind === 'receipt' ? `<section id="receiptCheck">
   ${field('receiptPrinted', 'Aufgedrucktes Total CHF', data.receipt_total ? (data.receipt_total / 100).toFixed(2) : '', 'number', 'id="receiptPrinted" min="0.01" max="999999.99" step="0.01" inputmode="decimal" placeholder="Optional"')}
   <strong id="receiptAmounts" aria-live="polite"></strong><p id="receiptDifference"></p>
   <label class="row" hidden><input id="receiptAck" type="checkbox">Abweichung geprüft und so übernehmen</label>
 </section>` : ''}
 ${submit(shopping ? 'Zu «Meine Liste» hinzufügen' : 'Geprüfte Preise speichern')}</form>`,
    true,
  )
  reconcileReceipt()
  $('#lines').addEventListener('input', reconcileReceipt)
  $('#receiptPrinted')?.addEventListener('input', reconcileReceipt)
  submitOnce($('#review'), async (ev) => {
    const f = ev.target.elements
    const items = $$('.import-line').map((line) => {
      const values = Object.fromEntries([...line.querySelectorAll('input,select')].map((el) => [el.name, el.value]))
      if (line.dataset.promo === 'yes') {
        values.promo = true
        if (line.dataset.regular && Number(line.dataset.original) === Number(values.price))
          values.regular = Number(line.dataset.regular)
      }
      return values
    })
    if (!items.length) return toast('Bitte mindestens eine Zeile eintragen.')
    if (shopping) {
      if (items.length > 100) return toast('Bitte höchstens 100 Artikel auf einmal übernehmen.')
      await api('items/import', 'POST', { items })
      filter = ''
      modal.close()
      await reload()
      go('list')
      toast(`${items.length} Artikel zu «Meine Liste» hinzugefügt.`)
      return
    }
    await api('imports', 'POST', {
      kind,
      shop: f.shop.value,
      observed: f.observed.value,
      receipt_total: f.receiptPrinted?.value ? Math.round(f.receiptPrinted.valueAsNumber * 100) : null,
      valid_from: f.start?.value,
      valid_to: f.end?.value,
      items,
    })
    if (kind === 'receipt') coachView.setMonth(f.observed.value.slice(0, 7))
    modal.close()
    await reload()
    toast(kind === 'receipt' ? 'Bon gespeichert. Spartipps findest du im Coach.' : 'Preise gespeichert.')
  })
}
async function showImport(id) {
  const b = D.imports.find((i) => i.id == id),
    lines = await api('imports/' + id)
  show(
    D.shops[b.shop] + ' · ' + date(b.observed),
    (b.kind === 'receipt' ? btn('coachImport:' + b.id, 'piggy-bank', 'Diesen Bon auswerten', 'soft full') : '') +
    lines
      .map(
        (o) =>
          `<div class="logo-row"><span class="grow"><b>${e(o.name)}</b><small>${qty(o)} ${e(o.condition)} ${o.valid_to ? ' · bis ' + date(o.valid_to) : ''}</small></span>${money(o.cents)}</div>`,
      )
      .join('') + btn('delimport:' + id, 'trash', 'Import löschen', 'mt danger full'),
  )
}
function ask(title, text, btnText, fn) {
  show(
    title,
    `<div class="stack"><p>${text}</p><button class="btn danger" id="yes">${btnText}</button></div>`,
  )
  const yes = $('#yes')
  yes.onclick = async () => {
    yes.disabled = true
    try {
      await fn()
      if (yes.isConnected) modal.close()
      await reload()
    } catch (err) {
      toast(err.message)
    } finally {
      yes.disabled = false
    }
  }
}
async function act(el) {
  const [key, value] = el.dataset.do.split(':')
  switch (key) {
    case 'nav':
      go(value)
      break
    case 'logout':
      await api('logout', 'POST')
      location.replace('/')
      break
    case 'lookup': {
      const a = rowById(value)
      el.disabled = true
      el.innerHTML = ic('loader-circle', 'spin') + 'Suche läuft …'
      try {
        const result = await api('lookup', 'POST', { name: a.name, unit: a.unit, quantity: a.quantity })
        if (modal.open && el.isConnected) {
          await reload()
          await detail(rowById(value) || a)
          const info = $('#liveInfo')
          if (info)
            info.textContent = result.busy
              ? 'Preisabruf läuft bereits.'
              : result.cached
                ? 'Kürzlich abgefragt.'
                : Object.keys(result.counts || {}).length === 2
                  ? 'Suche abgeschlossen.'
                  : 'Suche teilweise oder ganz fehlgeschlagen.'
        }
      } finally {
        el.disabled = false
        el.textContent = 'Erneut suchen'
      }
      break
    }
    case 'close':
      modal.close()
      break
    case 'lists':
      lists()
      break
    case 'list':
      if (value === 'orbit' && !D.orbit.connected) return orbit()
      filter = ''
      modal.close()
      await saveConfig({ active: value })
      break
    case 'limit':
      await saveConfig({ limit: Number(value) })
      break
    case 'household':
      await householdView.open()
      break
    case 'remember': {
      const r = rowById($('#detailRow').dataset.row)
      el.disabled = true
      try {
        await api('household/remember', 'POST', { query: r.name, product_id: Number(value) })
        await reload()
        if (el.isConnected && modal.open) await detail(rowById(r.id) || r)
      } finally {
        el.disabled = false
      }
      break
    }
    case 'smartQuery': {
      const r = rowById(value)
      const term = r?.name || sales.term.trim()
      if (!term) return toast('Gib zuerst einen Suchbegriff ein.')
      el.disabled = true
      el.innerHTML = ic('loader-circle', 'spin') + 'Produkte werden geprüft …'
      try {
        const info = await api('resolve', 'POST', { query: term })
        if (r) {
          await reload()
          if (el.isConnected && modal.open) await detail(rowById(value) || r)
        } else if (page === 'sales') await findSales(0)
        if (info.status === 'fallback') toast('KI nicht erreichbar. Es gelten die lokalen Treffer.')
        else if (info.status === 'off') toast('Die KI-Suche ist ausgeschaltet.')
      } finally {
        el.disabled = false
        el.innerHTML = ic('sparkles') + 'Mit KI prüfen'
      }
      break
    }
    case 'smartRefresh':
      smartKey = ''
      smartReprice = true
      autoResolve()
      break
    case 'settings':
      settings()
      break
    case 'store':
      storeDetail(value)
      break
    case 'singles':
      singles()
      break
    case 'smartDelivery':
      await deliveryView.resolve(el)
      break
    case 'onlineRefresh':
      await deliveryView.compare('refresh')
      break
    case 'basket':
      deliveryView.openCart(value)
      break
    case 'cartcopy':
    case 'cartplan':
      await deliveryView.copy(value, key === 'cartplan')
      break
    case 'packmore':
    case 'packless':
      await deliveryView.packs(Number(value), key === 'packmore' ? 1 : -1)
      break
    case 'sources':
      sources()
      break
    case 'trip':
      trip = !trip
      renderList()
      if (!trip) autoResolve()
      window.scrollTo(0, 0)
      break
    case 'add':
      editArticle()
      break
    case 'edit':
      editArticle(rowById(value))
      break
    case 'tick':
      await toggleItem(value)
      break
    case 'detail':
      await detail(rowById(value))
      break
    case 'remove':
      ask('Artikel entfernen?', e(rowById(value).name), 'Entfernen', () => api('items/' + value, 'DELETE'))
      break
    case 'filter':
      $('#listSearch').classList.toggle('hidden')
      filter = ''
      $('#searchList').value = ''
      $('#searchList').focus()
      $('#rows').innerHTML = rows()
      break
    case 'sort':
      choices(
        'Sortieren nach',
        { manual: 'Reihenfolge der Liste', name: 'Name A–Z', price: 'Preis absteigend', shop: 'Laden' },
        tabSort,
        'order',
      )
      break
    case 'order':
      tabSort = value
      modal.close()
      renderList()
      break
    case 'history':
      historic = rowById(value)
      go('history')
      break
    case 'refresh': {
      const r = await api('refresh', 'POST')
      modal.close()
      toast(r.note)
      if (r.started) {
        setTimeout(pollRefresh, 600)
        setTimeout(pollRefresh, 5000)
      }
      break
    }
    case 'reset':
      ask(
        'Beispielliste zurücksetzen?',
        'Änderungen an der Beispielliste werden verworfen. Deine eigene Liste und Orbit bleiben erhalten.',
        'Zurücksetzen',
        () => api('reset-sample', 'POST'),
      )
      break
    case 'orbit':
      orbit()
      break
    case 'connect':
      el.disabled = true
      try {
        location.href = (await api('orbit/connect', 'POST')).url
      } finally {
        el.disabled = false
      }
      break
    case 'sync':
      el.disabled = true
      try {
        const r = await api('orbit/sync', 'POST')
        await saveConfig({ active: 'orbit' })
        go('list')
        toast(r.count + ' offene Artikel aus Orbit.')
      } finally {
        el.disabled = false
      }
      break
    case 'disconnect':
      ask(
        'Orbit trennen?',
        'Die lokal gespeicherten Orbit-Artikel und Anmeldedaten werden gelöscht. In Orbit bleibt alles erhalten.',
        'Verbindung trennen',
        () => api('orbit', 'DELETE'),
      )
      break
    case 'offset':
      await findSales(Number(value))
      window.scrollTo(0, 0)
      break
    case 'pick': {
      const o = sales.items[value]
      if (D.prefs.active === 'orbit')
        return toast('Bitte Artikel in Orbit hinzufügen oder eine lokale Liste wählen.')
      if (o.condition)
        return toast(
          'Preis gilt nur unter dieser Bedingung – ' +
            o.condition +
            '. Im Plan werden frei verfügbare Preise verwendet.',
        )
      const caption = el.innerHTML
      el.disabled = true
      try {
        await api('items', 'POST', { name: o.name.slice(0, 120), quantity: o.quantity, unit: o.unit })
        el.innerHTML = ic('check') + 'Hinzugefügt'
        toast('Hinzugefügt · ' + titles[D.prefs.active])
        await reload(true)
      } finally {
        setTimeout(() => {
          el.disabled = false
          el.innerHTML = caption
        }, 900)
      }
      break
    }
    case 'kind':
      kind = value
      documentsPage()
      break
    case 'manual':
      review()
      break
    case 'line':
      $('#lines').insertAdjacentHTML('beforeend', importLine())
      reconcileReceipt()
      $('#lines').lastElementChild.querySelector('input').focus()
      break
    case 'drop':
      el.closest('.import-line').remove()
      reconcileReceipt()
      break
    case 'import':
      await showImport(value)
      break
    case 'coachImport': {
      const receipt = D.imports.find((b) => b.id === Number(value))
      if (receipt) {
        coachView.setMonth(receipt.observed.slice(0, 7), receipt.id)
        go('coach')
      }
      break
    }
    case 'delimport':
      ask('Import löschen?', 'Alle zugehörigen Preise werden auch aus dem Verlauf entfernt.', 'Löschen', async () => {
        await api('imports/' + value, 'DELETE')
        coachView.setMonth(undefined)
      },
      )
      break
  }
}
document.addEventListener('click', (ev) => {
  const btn = ev.target.closest('[data-do]')
  if (btn) act(btn).catch((err) => toast(err.message))
})
window.addEventListener('unhandledrejection', (ev) =>
  toast(ev.reason?.message || 'Die Verbindung wurde unterbrochen.'),
)
async function start() {
  const user = await api('session')
  if (!user.username) return accessPage(user.setup)
  username = user.username
  await reload()
  const outcome = new URLSearchParams(location.search).get('orbit')
  if (outcome) {
    history.replaceState(null, '', '/')
    toast(outcome === 'ok' ? 'Orbit verbunden.' : 'Verbindung fehlgeschlagen oder abgebrochen.')
  }
}
start().catch(() => {
  root.innerHTML = empty('Rappen nicht erreichbar', 'Bitte die Verbindung prüfen und die Seite neu laden.')
})

function accessPage(setup) {
  document.body.classList.add('access')
  root.innerHTML = `<section class="card auth-card">
  <div class="welcome"><div class="brand row"><img width="37" height="37" src="/static/icon.svg" alt="">Rappen</div></div>
  <form class="stack" id="login">
   <h1>${setup ? 'Konto einrichten' : 'Anmelden'}</h1>
   ${setup ? `<p class="small">Erstelle das erste Konto für deinen Haushalt. Den einmaligen Code findest du auf deinem Server in <code>/data/setup-code</code>.</p>${field('setup_code', 'Einrichtungscode', '', 'text', 'required autocomplete="one-time-code" spellcheck="false" autocapitalize="none"')}` : ''}
   ${field('username', 'Benutzername', '', 'text', 'autocomplete="username" required autocapitalize="none" maxlength="64"')}
   ${field('password', 'Passwort', '', 'password', setup ? 'minlength="12" maxlength="256" required autocomplete="new-password" placeholder="Mindestens 12 Zeichen"' : 'required autocomplete="current-password"')}
   <label class="row"><input type="checkbox" name="remember">30 Tage angemeldet bleiben</label>
   <div class="error" role="alert"></div>
   ${submit(setup ? 'Konto erstellen' : 'Anmelden', 'arrow-right')}
  </form></section>`
  $('#login').onsubmit = async (ev) => {
    ev.preventDefault()
    const form = ev.target,
      b = form.querySelector('button')
    const values = Object.fromEntries(new FormData(form))
    values.remember = form.elements.remember.checked
    if (setup) values.setup_code = values.setup_code.trim()
    b.disabled = true
    try {
      await api('login', 'POST', values)
      if (!(await api('session')).username)
        throw Error('Sitzung fehlt. Bitte HTTPS-Adresse und Browser-Cookies prüfen.')
      location.reload()
    } catch (err) {
      form.querySelector('.error').textContent = err.message
    } finally {
      b.disabled = false
    }
  }
}
