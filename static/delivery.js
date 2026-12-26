'use strict'

// The independent delivery view never edits the shopping list or retailer accounts.
const deliveryView = (() => {
  const stores = ['migros', 'coop']
  let version = 0,
    timer,
    config,
    results,
    inputs,
    signature,
    selectedShop
  const range = (lo, hi) => (lo === hi ? money(lo) : money(lo) + '–' + (hi / 100).toFixed(2))
  const link = (url, text) =>
    `<a href="${e(url)}" target="_blank" rel="noopener noreferrer">${e(text)} ${ic('arrow-up-right')}</a>`
  const valueRow = (key, val) =>
    `<div class="spread cost"><span>${key}</span><b class="money">${val}</b></div>`
  const shopHead = (id, desc) =>
    `<div class="row">${logo(id)}<div class="grow"><h3>${e(config.shops[id].label)}</h3><small>${desc}</small></div></div>`
  function tariffs(id) {
    const info = config.shops[id]
    return `<details class="tariff"><summary>Tarif und Bedingungen</summary><p>${e(info.tariff)}</p>
    <ul>${info.notes.map((x) => `<li>${e(x)}</li>`).join('')}</ul>
    ${info.sources.map((s, i) => link(s, i ? 'Quelle ' + (i + 1) : 'Lieferbedingungen')).join(' · ')}</details>`
  }
  function delta(q) {
    if (q.delta_min == null) return ''
    const lo = q.delta_min,
      hi = q.delta_max
    if (lo === 0 && hi === 0) return 'Gleich teuer wie vor Ort'
    if (hi <= 0) return range(-hi, -lo) + ' günstiger als vor Ort'
    if (lo >= 0) return range(lo, hi) + ' teurer als vor Ort'
    return 'Je nach Lieferfenster ' + money(-lo) + ' günstiger bis ' + money(hi) + ' teurer'
  }
  function windowLabel(q) {
    if (!q.delivery_start) return ''
    // Migros returns Swiss wall time without a UTC offset. Do not interpret it as device time.
    const local = (stamp) => {
      if (/^\d{4}-\d\d-\d\dT\d\d:\d\d(:\d\d(\.\d+)?)?$/.test(stamp))
        return date(stamp.slice(0, 10)) + ', ' + stamp.slice(11, 16)
      return date(stamp, true)
    }
    const start = local(q.delivery_start)
    const end = q.delivery_end && local(q.delivery_end)
    return (
      '<br>Fenster ' +
      e(start) +
      (end ? '–' + e(start.slice(0, 10) === end.slice(0, 10) ? end.slice(-5) : end) : '') +
      ' (unreserviert)'
    )
  }
  function summary(id, q) {
    if (!q)
      return `<section class="card pad stack">${shopHead(id, 'Lieferung ab ' + money(config.shops[id].minimum))}<p class="small">${e(config.shops[id].tariff)}</p>${tariffs(id)}</section>`
    if (q.status !== 'ready')
      return `<section class="card pad stack">${shopHead(id, q.status === 'loading' ? 'Onlinepreise werden gesucht …' : 'Kein Vergleich verfügbar')}${q.status === 'loading' ? `<div class="row small">${ic('loader-circle', 'spin')} Die Liste bleibt während der Suche nutzbar.</div>` : note(e(q.error))}${tariffs(id)}</section>`
    const missing = q.lines.filter((x) => !x.selected).map((x) => e(x.item.name))
    const promoCount = q.lines.filter((x) => x.selected?.promo).length
    const stamp = q.postcode_checked
      ? 'Bestand für ' + results.postcode + ' geprüft'
      : 'Online-Sortiment · PLZ im Shop prüfen'
    const partial = missing.length > 0
    const caption = q.eligible ? range(q.total_min, q.total_max) : money(q.subtotal)
    const diff = delta(q)
    const frozen = id === 'migros' && q.lines.some((x) => x.selected?.delivery_note === 'Tiefgekühlt')
    const extra = q.lines.reduce((n, x) => n + (x.selected?.extra || 0), 0)
    return `<section class="card pad stack delivery-card" data-shop="${id}">
      ${shopHead(id, `${q.count} von ${results.requested} Artikeln${promoCount ? ' · ' + promoCount + ' in Aktion' : ''}${extra ? ' · ' + extra + ' Zusatzpackung' + (extra > 1 ? 'en' : '') : ''}`)}
      <div class="quote-price"><small>${q.eligible ? 'Geschätzter Lieferpreis inkl. Gebühren' : 'Warenwert · ' + (partial ? 'unvollständig' : 'unter Mindestwert')}</small>
      <strong class="money">${caption}</strong>${diff ? `<b class="${q.delta_max < 0 ? 'saving-text' : ''}">${diff}</b>` : ''}</div>
      <div class="costs">${q.eligible ? valueRow('Warenwert', money(q.subtotal)) + valueRow('Lieferung', money(q.shipping)) + valueRow('Zeitfenster', q.surcharge == null ? 'CHF 0–2.00' : money(q.surcharge)) + (q.additional ? valueRow('Weitere Kosten', money(q.additional)) : '') : valueRow('Mindestbestellwert', money(q.minimum))}
      ${q.shortfall ? valueRow('Es fehlen noch', money(q.shortfall)) : ''}</div>
      ${partial ? note('Ohne Angebot für ' + missing.join(', ') + '.') : ''}
      ${q.count ? btn('basket:' + id, 'shopping-cart', 'Warenkorb prüfen', 'full ' + (q.eligible ? 'primary' : 'soft')) : ''}
      <small>${stamp}${windowLabel(q)}<br>Preisabruf ${date(q.checked, true)}${q.lines.some((x) => x.selected?.variable_weight) ? '<br>Gewichtsartikel werden beim Packen gewogen.' : ''}${frozen ? '<br>Falls du die Tiefkühlbox behältst, trage CHF 20 Depot unter Zusatzkosten ein.' : ''}</small>
      ${tariffs(id)}</section>`
  }
  function showResults() {
    const root = $('#deliveryResults')
    if (!root) return
    const local = results?.local
    const single = local?.groups.length > 1 && local.baseline
    const totals = stores
      .filter((s) => results?.online[s].eligible)
      .sort((a, b) => results.online[a].total_min - results.online[b].total_min)
    const ref = local
      ? `<section class="store-reference card pad">
     <div class="spread wrap"><h3 class="row">${ic('store')}Vor Ort</h3><b class="money">${money(local.total)}${local.complete ? '' : ' · Teilbetrag'}</b></div>
     <div class="row wrap">${local.groups.map((g) => `<div class="inline">${logo(g.shop)}${label(g.shop)} · ${money(g.total)}</div>`).join('')}${local.fee ? ' + ' + money(local.fee) + ' Zusatzkosten' : ''}</div>
     ${single ? valueRow('Nur ' + label(single.shop), money(single.total)) : ''}
     ${totals.length ? '<div class="delivery-totals"><small>Mit Lieferung · Schätzung</small>' + totals.map((s) => valueRow(label(s), range(results.online[s].total_min, results.online[s].total_max))).join('') + '</div>' : ''}
     <small>${local.complete ? '' : `Es fehlen Preise für ${local.missing.map(e).join(', ')}. Kein direkter Preisvergleich möglich. `}${e(local.note)}</small></section>`
      : ''
    root.innerHTML =
      ref + `<div class="delivery-grid">${stores.map((s) => summary(s, results?.online[s])).join('')}</div>`
    const button = $('#deliveryForm [type=submit]')
    const loading = stores.some((s) => results?.online[s]?.status === 'loading')
    button.innerHTML = loading ? ic('loader-circle', 'spin') + 'Suche läuft' : ic('search') + 'Vergleichen'
    button.disabled = loading
    $('#newPrices').hidden = !local || loading
    const aiButton = $('[data-do=smartDelivery]')
    if (aiButton) aiButton.hidden = !stores.some((s) => results?.online[s]?.status === 'ready') || loading
  }
  function formOptions() {
    const f = $('#deliveryForm').elements
    return {
      postcode: f.postcode.value.trim(),
      auto: f.auto.checked,
      delivery_pass: f.pass.value === 'pass',
      first_order: f.pass.value === 'first',
      migros_slot: f.migrosSlot.value === '' ? null : Number(f.migrosSlot.value),
      coop_slot: Number(f.coopSlot.value),
      additional: Object.fromEntries(stores.map((s) => [s, Math.round(Number(f[s].value) * 100)])),
    }
  }
  function stop() {
    version++
    clearTimeout(timer)
  }
  async function request(action, settings) {
    stop()
    const seq = version
    const form = $('#deliveryForm')
    if (!form) return
    const submitButton = form.querySelector('[type=submit]')
    submitButton.disabled = true
    try {
      const data = await api('delivery', 'POST', { action, ...settings })
      if (seq !== version || !form.isConnected) return
      inputs = { ...settings, basket: data.basket }
      results = data
      showResults()
      if (action === 'resolve') {
        toast(
          Object.values(data.ai).some((r) => r.status === 'fallback')
            ? 'KI teilweise nicht erreichbar. Prüfe die Treffer.'
            : 'KI-Prüfung abgeschlossen.',
        )
      }
      if (selectedShop && modal.open && $('#cartLines')) {
        if (data.online[selectedShop].status === 'ready') openCart(selectedShop, true)
        else modal.close()
      }
      if (stores.some((id) => data.online[id].status === 'loading'))
        timer = setTimeout(() => request('poll', inputs), 2000)
    } catch (err) {
      if (seq !== version) return
      submitButton.disabled = false
      submitButton.innerHTML = ic('search') + 'Vergleichen'
      if (action !== 'adjust' && action !== 'resolve') {
        inputs = null
        results = null
        if (selectedShop && modal.open) modal.close()
        showResults()
      }
      toast(err.message)
    }
  }
  function compare(action = 'compare') {
    const form = $('#deliveryForm')
    if (!form.reportValidity()) return
    const settings = formOptions()
    const choices = settings.postcode === inputs?.postcode ? inputs.choices || {} : {}
    selectedShop = null
    return request(action, { ...settings, choices: action === 'refresh' ? {} : choices })
  }
  async function render() {
    stop()
    const seq = version
    selectedShop = null
    const rows = D.plan.rows.filter((x) => !x.done)
    const n = rows.length
    const next = JSON.stringify(rows.map((r) => [r.name, r.quantity, r.unit]))
    root.innerHTML = `<div class="heading spread"><h1>Liefervergleich</h1>${btn('nav:list', 'shopping-basket', 'Zur Liste')}</div>
    <div class="delivery-page stack" id="deliveryView">${n ? '<div class="busy">Lieferoptionen werden geladen …</div>' : empty('Keine offenen Artikel', 'Füge deiner Einkaufsliste zuerst Produkte hinzu.', btn('nav:list', 'list-plus', 'Einkaufsliste', 'primary'))}</div>`
    try {
      const response = await api('delivery')
      if (seq !== version || !$('#deliveryView')) return
      config = response
    } catch (err) {
      if (seq === version) $('#deliveryView').innerHTML = note(e(err.message))
      return
    }
    const { postcode = '', delivery_pass = false, auto = false } = config.settings
    const same = results?.list === D.prefs.active && inputs?.postcode === postcode && signature === next
    signature = next
    if (!same) {
      results = null
      inputs = null
    }
    if (!n) {
      if (auto) {
        const pause = document.createElement('button')
        pause.className = 'btn'
        pause.textContent = 'Automatische Online-Abfragen ausschalten'
        pause.onclick = async () => {
          try {
            await api('delivery/pause', 'POST')
            pause.remove()
            toast('Automatische Abfragen ausgeschaltet')
          } catch (err) {
            toast(err.message)
          }
        }
        $('#deliveryView').append(pause)
      }
      return
    }
    const f = { ...inputs, delivery_pass, auto, postcode }
    const benefits = { none: 'Regulärer Tarif', pass: 'Lieferpass vorhanden' }
    if (config.shops.migros.first_order_available) benefits.first = 'Erstlieferung bis 31.12.2026'
    $('#deliveryView').innerHTML = `<form class="card pad stack" id="deliveryForm">
      <div class="spread wrap"><h2>${titles[D.prefs.active]}</h2><span class="pill">${n} offen</span></div>
      <p class="small">Je ein Warenkorb bei Migros und Coop. Verglichen werden die offenen Artikel deiner Liste mit dem Einkauf vor Ort.</p>
      <div class="location-fields">${field('postcode', 'Liefer-PLZ', postcode, 'text', 'required inputmode="numeric" autocomplete="postal-code" pattern="[1-9][0-9]{3}" maxlength="4" placeholder="PLZ"')}${submit('Vergleichen', 'search')}</div>
      <details class="options"><summary>Lieferfenster und Zusatzkosten</summary>
      <div class="delivery-grid">
      <div class="stack"><h3>Migros Online</h3><label>Zeitfenster-Zuschlag${select('migrosSlot', { '': 'Noch offen · CHF 0–2', 0: 'Ohne Zuschlag', 100: 'CHF 1.00', 200: 'CHF 2.00' }, f.migros_slot ?? '')}</label>
      <label>Vorteil${select('pass', benefits, f.delivery_pass ? 'pass' : f.first_order ? 'first' : 'none')}</label>
      ${field('migros', 'Weitere Kosten, z. B. Depot (CHF)', (f.additional?.migros || 0) / 100, 'number', 'min="0" max="1000" step="0.01" inputmode="decimal"')}</div>
      <div class="stack"><h3>Coop Supermarkt</h3><label>Lieferart${select('coopSlot', { 0: 'Standard', 500: 'Am gleichen Tag · + CHF 5' }, f.coop_slot || 0)}</label>
      ${field('coop', 'Weitere Kosten (CHF)', (f.additional?.coop || 0) / 100, 'number', 'min="0" max="1000" step="0.01" inputmode="decimal"')}
      <small>Trage hier zusätzliche Beträge aus dem Shop ein. Die Versandkosten rechnet Rappen selbst ein.</small></div></div></details>
      <label class="row"><input name="auto" type="checkbox" ${f.auto ? 'checked' : ''}>Onlinepreise automatisch aktualisieren</label>
      <small>Beim Vergleich gehen Suchbegriffe an beide Shops und die PLZ an Migros. Die PLZ bleibt für deinen Haushalt gespeichert. Mit automatischer Aktualisierung wird die aktive Liste regelmässig neu abgefragt.</small>
      <div class="spread wrap" id="newPrices" hidden><small>Preise bis zu 3 Stunden gespeichert</small>${btn('onlineRefresh', 'refresh-cw', 'Neu abrufen', 'soft')}</div>
      ${D.smart.enabled ? btn('smartDelivery', 'sparkles', 'Warenkörbe mit KI prüfen', 'soft full') : ''}
      </form>
      <div id="deliveryResults" class="stack" aria-live="polite"></div>
      <section class="card pad stack">${shopHead('aldi', 'In der Schweiz eingestellt')}<p class="small">${e(config.shops.aldi.tariff)} ALDI bleibt im Filialvergleich. ${link(config.shops.aldi.sources[1], 'Hintergrund')}</p></section>
      <small>Die Lieferung wird erst im Shop bestätigt. Aktionen, Gewichte, Zeitfenster und regionale Verfügbarkeit können den Endpreis ändern.</small>`
    const form = $('#deliveryForm')
    form.onsubmit = (ev) => {
      ev.preventDefault()
      compare()
    }
    form.oninput = (ev) => {
      if (ev.target.name === 'postcode') {
        stop()
        results = null
        showResults()
      }
    }
    form.onchange = async (ev) => {
      if (ev.target.name === 'auto' && !ev.target.checked) {
        ev.target.disabled = true
        try {
          await api('delivery/pause', 'POST')
          if (inputs) inputs.auto = false
          toast('Automatische Abfragen ausgeschaltet')
        } catch (err) {
          ev.target.checked = true
          toast(err.message)
        } finally {
          ev.target.disabled = false
        }
        return
      }
      if (!results || ev.target.name === 'postcode') return
      if (ev.target.name === 'auto') await compare()
      else if (form.checkValidity()) request('adjust', { ...inputs, ...formOptions() })
    }
    showResults()
    if (postcode)
      await request('cached', { ...formOptions(), choices: inputs?.choices || {}, basket: inputs?.basket })
  }
  function cartLine(s, line, i) {
    const a = line.selected
    const item = `<strong>${e(line.item.name)}</strong> · ${qty(line.item)}`
    if (!a)
      return `<div class="delivery-line">${item}<div class="danger">Kein passender Onlinepreis</div></div>`
    return `<section class="delivery-line stack">
      <div class="spread"><div class="grow">${item}</div><b class="money">${money(a.total)}</b></div>
      <div>${link(a.url, a.name)} ${promo(a)}
      <small class="subline">${a.packs} × ${e(a.pack_label || '') || qty(a)} zu ${money(a.cents)}${a.variable_weight ? ' · Gewicht geschätzt' : ''}${a.extra ? ' · ' + a.extra + ' zusätzlich' : ''}</small>
      ${a.match !== 'Regeln' || a.reasons?.length ? evidence(a) : ''}
      ${a.delivery_note ? note(e(a.delivery_note)) : ''}</div>
      <div class="spread wrap">${
        line.choices.length > 1
          ? `<label class="grow">Produkt wählen${select(
              'pick' + i,
              Object.fromEntries(
                line.choices.map((o, j) => [
                  j,
                  money(o.total) +
                    ' · ' +
                    o.name +
                    ' · ' +
                    (o.pack_label || qty(o)) +
                    (o.delivery_note ? ' · ' + o.delivery_note : ''),
                ]),
              ),
              line.choices.findIndex((o) => o.url === a.url),
              'data-line="' + i + '"',
            )}</label>`
          : '<small class="grow">Packungen</small>'
      }
      <div class="row gap6">${sq('packless:' + i, 'minus', 'Zusatzpackung entfernen', '')}${a.packs}${sq('packmore:' + i, 'plus', 'Packung ergänzen', '')}</div></div></section>`
  }
  function openCart(id, keep = false) {
    const q = results.online[id]
    if (q.status !== 'ready') return
    selectedShop = id
    const old = keep ? modal.scrollTop : 0
    const first = q.lines.find((r) => r.selected)?.selected
    show(
      q.label,
      `<div class="stack delivery-basket">
    <div class="quote-price"><small>${q.count} von ${results.requested} · ${q.eligible ? 'inkl. Lieferung' : 'Warenwert'}</small>
    <strong>${q.eligible ? range(q.total_min, q.total_max) : money(q.subtotal)}</strong>
    ${q.shortfall ? '<b>Noch ' + money(q.shortfall) + ' bis zum Mindestwert</b>' : ''}${q.complete ? '' : '<b>Unvollständiger Warenkorb</b>'}</div>
    <div class="stack">${btn('cartcopy:' + id, 'copy', 'Einkaufsliste kopieren', 'full soft')}
    ${
      first
        ? `<details class="transfer" ${keep && $('.transfer')?.open ? 'open' : ''}><summary>${id === 'migros' ? 'Mit Warenkorbhelfer übertragen' : 'Produkte bei Coop öffnen'}</summary>
    <div class="stack"><p>Installiere das optionale ${link('/static/warenkorb.user.js', 'Browserskript')} mit einem Userscript-Manager im Shopbrowser. Kopiere den Plan, öffne das erste Produkt und füge den Plan unter «Rappen» ein.</p>
    <p>${id === 'migros' ? 'Wähle «Online bestellen» für PLZ ' + results.postcode + '. Bestätige jedes Produkt. Der Helfer übernimmt die Packungszahl, wenn Preis und Menge eindeutig sind.' : 'Der Helfer führt dich zur jeweiligen Produktseite. Füge die Packungen dort selbst hinzu.'} Ohne Skript kannst du die Produktlinks direkt verwenden. Es wird nichts bestellt.</p>
    ${btn('cartplan:' + id, 'copy', 'Plan kopieren', 'primary full')}${link(first.url, 'Erstes Produkt öffnen')}</div></details>`
        : ''
    }</div>
    <small>Die Mindestmenge wird aus deiner Liste berechnet. Weitere Packungen und eine andere Produktauswahl gelten nur für diesen Vergleich.</small>
    <div id="cartLines">${q.lines.map((r, i) => cartLine(id, r, i)).join('')}</div></div>`,
      true,
    )
    q.lines.forEach((line, i) => {
      const a = line.selected
      if (!a) return
      $('[data-do="packless:' + i + '"]').disabled = !a.extra
      $('[data-do="packmore:' + i + '"]').disabled = a.extra >= 50 || a.packs >= a.max_packs
    })
    $('#cartLines').onchange = (ev) => {
      const i = Number(ev.target.dataset.line)
      adjust(i, q.lines[i].choices[Number(ev.target.value)].url, 0)
    }
    modal.scrollTop = old
  }
  async function adjust(i, url, extra) {
    const id = selectedShop
    if (!id || !$('#cartLines') || $('#cartLines').inert) return
    const picks = { ...inputs.choices?.[id], [i]: { url, extra } }
    const el = $('#cartLines')
    el.inert = true
    await request('adjust', { ...inputs, choices: { ...inputs.choices, [id]: picks } })
    if (el.isConnected) {
      el.inert = false
      const focus = el.querySelector('[data-line="' + i + '"]')
      if (focus)
        focus.value = results.online[id].lines[i].choices.findIndex(
          (o) => o.url === results.online[id].lines[i].selected.url,
        )
    }
  }
  async function copy(id, plan) {
    const q = results.online[id]
    const products = new Map()
    for (const { selected: r } of q.lines) {
      if (!r) continue
      if (!products.has(r.url)) products.set(r.url, { url: r.url, name: r.name, packs: 0, cents: r.cents })
      products.get(r.url).packs += r.packs
    }
    const items = [...products.values()]
    if (plan && (items.length > 50 || items.some((r) => r.packs > 20 || r.cents > 100000)))
      return toast(
        'Für den Helfer höchstens 50 Produkte und 20 Packungen je Artikel. Nutze die Einkaufsliste.',
      )
    const txt = plan
      ? JSON.stringify({ app: 'Rappen', version: 1, shop: id, postcode: results.postcode, items })
      : [
          q.label + ' · ' + results.postcode,
          ...q.lines.map(({ item, selected: o }) =>
            o ? o.packs + ' × ' + o.name + ' · ' + money(o.total) + '\n' + o.url : item.name + ' · fehlt',
          ),
          q.eligible
            ? 'Inkl. Lieferung ' + range(q.total_min, q.total_max)
            : 'Teilbetrag ' + money(q.subtotal),
        ].join('\n')
    try {
      await navigator.clipboard.writeText(txt)
      const b = $('[data-do="' + (plan ? 'cartplan' : 'cartcopy') + ':' + id + '"]')
      if (b) b.innerHTML = ic('check') + 'Kopiert'
    } catch {
      show(
        'Zum Kopieren',
        `<label>Text markieren und kopieren<textarea rows="8" readonly>${e(txt)}</textarea></label>${btn('basket:' + id, 'arrow-left', 'Zum Warenkorb', 'mt')}`,
      )
      $('dialog textarea').select()
    }
  }
  function packs(i, change) {
    const o = results.online[selectedShop].lines[i].selected
    return adjust(i, o.url, o.extra + change)
  }
  async function resolve(button) {
    if (!results || !inputs?.basket) return
    button.disabled = true
    button.innerHTML = ic('loader-circle', 'spin') + 'Prüfung läuft …'
    try {
      await request('resolve', inputs)
    } finally {
      button.disabled = false
      button.innerHTML = ic('sparkles') + 'Warenkörbe mit KI prüfen'
    }
  }
  return { render, openCart, packs, compare, copy, stop, resolve }
})()
