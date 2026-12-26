'use strict'

const coachView = (() => {
  let month,
    batch = null,
    trendCategory = '',
    tipCategory = '',
    version = 0,
    data
  function setMonth(value, selected = null) {
    month = value
    batch = selected
    tipCategory = ''
  }
  const categoryOptions = (all, categories) =>
    Object.fromEntries([['', all], ...categories.map((r) => [r.id, r.label])])
  const countText = (n, singular = 'Bon', plural = 'Bons') => e(n) + ' ' + (n === 1 ? singular : plural)
  const positions = (n) => countText(n, 'Position', 'Positionen')
  const monthText = (m) =>
    new Date(m + '-15T12:00:00Z').toLocaleDateString('de-CH', {
      month: 'long',
      year: 'numeric',
      timeZone: 'Europe/Zurich',
    })
  const amount = (n) => (n > 0 ? '+' : '') + money(n)
  const link = (url, title) =>
    `<a href="${e(url)}" rel="noreferrer noopener" target="_blank">${e(title)} ${ic('arrow-up-right')}</a>`
  function seasonal(s) {
    if (!s) return ''
    const p = s.comparison
    return `<div class="season"><div class="row">${ic('leaf')}<b>${e(s.label)} ausser Saison</b></div>
      <p>Im betreffenden Monat ausserhalb der Schweizer Saison.${s.alternatives.length ? ' In der Schweiz erhältlich sind zum Beispiel ' + s.alternatives.map(e).join(', ') + '.' : ''}</p>
      ${p ? `<p><b>Andere Sorte für deinen nächsten Einkauf</b><br>${e(p.name)} · ${p.packs} × ${qty(p)} für ${money(p.total)}. Das sind ${money(p.difference)} weniger als auf dem Bon. ${source(p)}</p>` : ''}
      <small>Der Kalender allein belegt keinen Preisaufschlag. ${link(s.url, 'Saisonkalender')}</small></div>`
  }
  function basketSelect() {
    if (!data.baskets.length) return ''
    return `<label class="coach-picker">
      <span>Auswertung</span>
      <select id="coachBatch" name="batch">
        <option value="">Ganzer Monat · ${countText(data.baskets.length)}</option>
        ${data.baskets
          .map(
            (b) =>
              `<option value="${e(b.id)}" ${batch === b.id ? 'selected' : ''}>${date(b.observed)} · ${label(b.shop)} · ${money(b.spent)} · Bon ${e(b.id)}</option>`,
          )
          .join('')}
      </select>
    </label>`
  }
  function partial(bon) {
    if (!data.incomplete) return ''
    const detail =
      bon && bon.printed != null
        ? `Auf dem Bon stehen ${money(bon.printed)}. Die erfassten Zeilen weichen um ${money(Math.abs(bon.printed - bon.spent))} ab.`
        : `Bei ${countText(data.incomplete)} weicht die Summe der Positionen vom Bonbetrag ab.`
    return `<div class="coach-partial row" role="status">${ic('info')}<span><b>Nur Teilbeträge</b>${detail} Prüfe die Positionen unter Belege.</span></div>`
  }
  function overview() {
    const r = data.stats
    const bon = data.baskets.find((b) => b.id === batch)
    const remaining = r.goal - r.spent
    const comparison =
      !batch && r.previous != null && data.receipts
        ? `<small>${amount(r.spent - r.previous)} zum Vergleichszeitraum bis ${date(data.previous_end)}</small>`
        : ''
    return `<section class="coach-total card pad stack">
      ${basketSelect()}
      <div class="spread wrap">${bon ? shop(bon.shop) : `<span class="row">${ic('receipt-text')}Erfasste Ausgaben</span>`}
        <span class="pill">${bon ? positions(bon.lines) : countText(data.receipts)}</span></div>
      <strong id="coachSpent">${money(r.spent)}</strong>
      ${partial(bon)}
      ${
        !batch && r.goal
          ? `<div class="stack coach-progress"><progress aria-label="Monatsbudget" max="${e(r.goal)}" value="${e(r.spent)}"></progress>
        <b>${money(Math.abs(remaining))} ${remaining >= 0 ? 'bis zum Monatsziel' : 'über Monatsziel'}</b>
        <small>${money(r.goal)} im Monat · rund ${money(data.weekly)} pro Woche</small></div>`
          : ''
      }
      ${comparison}
      ${
        bon
          ? `<small>Bon vom ${date(bon.observed)} · Summe der erfassten Positionen</small>
          <button class="btn full" id="coachWholeMonth">${ic('calendar-days')}Ganzen Monat anzeigen</button>`
          : `<small>Bestätigte Bons bis ${date(data.end)}. Fehlende Belege können den Vergleich verzerren.</small>
          ${data.duplicates.map((r) => note(label(r.shop) + ' · ' + date(r.day) + ' · ' + e(r.count) + ' identische Bons. Bitte unter Belege prüfen. Alle sind eingerechnet.')).join('')}
          <button class="btn full" id="coachGoals">${ic('sliders-horizontal')}${r.goal ? 'Budget anpassen' : 'Budgetziele setzen'}</button>`
      }
      ${data.receipts || data.rules.length ? `<div class="coach-jump">${data.receipts ? '<button data-jump="coachAmounts">Ausgaben</button><button data-jump="coachTrend">Verlauf</button><button data-jump="coachTips">Spartipps</button>' : ''}${data.rules.length ? '<button data-jump="coachRules">Regeln</button>' : ''}</div>` : ''}
    </section>`
  }
  function expenses() {
    const spent = data.stats.spent
    return `<section class="card pad stack" id="coachAmounts">
      <h2>Wohin geht das Geld?</h2>
      <small>Tippe auf eine Kategorie, um die Positionen anzusehen oder die Zuordnung zu ändern.</small>
      <div>${data.categories
        .filter((r) => r.lines || r.spent || (!batch && r.goal))
        .map((r) => {
          const delta = batch ? null : r.difference
          const comp =
            delta != null
              ? `${money(Math.abs(delta))} ${delta > 0 ? 'über' : delta < 0 ? 'unter' : 'auf'} dem zeitanteiligen Ziel`
              : !batch && r.previous != null && r.spent
                ? amount(r.spent - r.previous) + ' zum Vormonatszeitraum'
                : ''
          const percent = spent ? Math.round((r.spent * 1000) / spent) / 10 : 0
          return `<button class="coach-group" data-category="${e(r.id)}" ${r.lines ? 'aria-haspopup="dialog"' : 'disabled'}>
          <span class="spread wrap"><b>${e(r.label)}</b><b class="money">${money(r.spent)}</b></span>
          <progress max="${e(spent || 1)}" value="${e(r.spent)}" aria-label="${e(r.label)}" class="${delta > 0 ? 'over' : ''}"></progress>
          <span class="spread gap6"><small>${percent} % · ${positions(r.lines)}</small>${r.lines ? ic('chevron-right') : ''}</span>
          ${!batch && r.goal ? `<small>Monatsziel ${money(r.goal)}</small>` : ''}
          ${comp ? `<small class="${delta > 0 ? 'warn' : ''}">${comp}</small>` : ''}</button>`
        })
        .join('')}</div>
      ${batch ? '' : '<small>Ein tiefer Betrag kann an fehlenden Bons oder Vorräten liegen. Das Budget ist eine Orientierung, keine Empfehlung zum Mehrkauf.</small>'}
      ${
        batch
          ? ''
          : `<details><summary>Ausgaben je Laden</summary>${Object.entries(data.stores)
              .map(([id, n]) => `<div class="spread">${shop(id)}<b>${money(n)}</b></div>`)
              .join('')}</details>`
      }
    </section>`
  }
  function trend() {
    if (!data.trend.some((r) => r.receipts)) return ''
    return `<section class="card pad stack" id="coachTrend">
      <div><h2>Sechs Monate im Blick</h2>
        <small>Alle erfassten Bons bis ${date(data.end)}${batch ? ' · ganzer Monat je Säule' : ''}</small></div>
      ${select('trendCategory', categoryOptions('Alle Kategorien', data.categories), trendCategory, 'id="coachTrendCategory" aria-label="Kategorie für den Verlauf"')}
      <div id="coachBars"></div>
      <small>Strich = kein Bon.${data.trend.some((r) => r.incomplete) ? ' * Teilbetrag bei abweichender Bonsumme.' : ''} Tippe auf einen Monat für den Betrag.</small>
    </section>`
  }
  function drawTrend(selected = month) {
    const chart = $('#coachBars')
    if (!chart) return
    const values = data.trend.map((r) =>
      r.receipts ? (trendCategory ? r.categories[trendCategory] || 0 : r.spent) : null,
    )
    const max = Math.max(1, ...values)
    chart.innerHTML = `<div class="coach-bar-grid">${data.trend
      .map((r, i) => {
        const value = values[i]
        const name = monthText(r.month)
        const caption = value == null ? 'Kein Bon' : money(value) + (r.incomplete ? ' · Teilbetrag' : '')
        const short = name.substring(0, 3) + (r.incomplete ? '*' : '')
        return `<button data-trend-month="${e(r.month)}" aria-label="${e(name)} · ${caption}" aria-pressed="false">
        <span class="coach-track">${value == null ? '<span class="coach-gap">–</span>' : `<span class="coach-fill" style="height:${(value / max) * 100}%"></span>`}</span>
        ${e(short)}</button>`
      })
      .join('')}</div><div class="coach-readout spread wrap" aria-live="polite"></div>`
    const choose = (id) => {
      const i = data.trend.findIndex((r) => r.month === id)
      const row = data.trend[i]
      if (!row) return
      chart
        .querySelectorAll('button')
        .forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.trendMonth === id)))
      chart.querySelector('.coach-readout').innerHTML =
        `<span><b>${e(monthText(id))}</b><small>${row.receipts ? countText(row.receipts) : 'Kein Bon erfasst'}${row.incomplete ? ' · Teilbetrag' : ''}</small></span><strong>${money(values[i])}</strong>`
    }
    chart.querySelectorAll('button').forEach((b) => (b.onclick = () => choose(b.dataset.trendMonth)))
    choose(selected)
  }
  function potential() {
    const ranked = data.categories.filter((r) => r.potential > 0).sort((a, b) => b.potential - a.potential)
    if (!ranked.length && data.categories.some((r) => r.optional > 0)) return ''
    if (!ranked.length) return `<section class="card pad stack" id="coachPotential"><h2>Preisvergleich im selben Laden</h2>
      <p class="small">Für deine Artikel ist im erfassten Sortiment kein günstigerer, ausreichend vergleichbarer Ersatz belegt. Bei fehlenden Mengen oder abweichender Qualität bleibt der Preisvergleich offen.</p></section>`
    const total = ranked.reduce((sum, r) => sum + r.potential, 0)
    const best = data.tips
      .filter((t) => t.alternative)
      .sort((a, b) => b.alternative.saving - a.alternative.saving)[0]
    return `<section class="card pad stack" id="coachPotential">
      <div class="spread wrap"><h2>Wo kannst du sparen?</h2><strong>${money(total)}</strong></div>
      <small>Preisunterschied bei einem erneuten Einkauf heute im selben Laden. Pro Produkt und Menge zählt nur der letzte Kauf. Saison und frühere Preise sind hier ausgenommen.</small>
      <div>${ranked
        .map(
          (r, i) => `<button class="coach-rank" data-tip-category="${e(r.id)}">
        <span class="coach-place">${i + 1}</span><span class="grow">${e(r.label)}<small>${countText(r.swaps, 'Alternative', 'Alternativen')}</small></span>
        <b class="money">${money(r.potential)}</b>${ic('chevron-right')}</button>`,
        )
        .join('')}</div>
      ${
        best
          ? `<button id="coachBest" class="coach-best">
        <span class="grow"><strong>Grösster Einzelvorteil · ${money(best.alternative.saving)}</strong>
        <span>${e(best.receipt.name)} → ${e(best.alternative.name)}</span></span>${ic('arrow-down')}</button>`
          : ''
      }
    </section>`
  }
  function optionalSavings() {
    const ranked = data.categories.filter((r) => r.optional > 0).sort((a,b) => b.optional - a.optional)
    if (!ranked.length) return ''
    const sum = ranked.reduce((n,r) => n + r.optional, 0)
    return `<section class="card pad stack" id="coachOptions">
      <div class="spread wrap"><h2>Andere Varianten prüfen</h2><strong>bis ${money(sum)}</strong></div>
      <p class="small">So viel weniger kosten die vorgeschlagenen Packungen zusammen, falls die andere Sorte, Marke oder Grösse für euch passt. Pro Produkt und Menge zählt der letzte Kauf.</p>
      <div>${ranked.map((r,i) => `<button class="coach-rank" data-tip-category="${e(r.id)}">
      <span class="coach-place">${i+1}</span><span class="grow">${e(r.label)}</span>
      <b class="money">${money(r.optional)}</b>${ic('chevron-right')}</button>`).join('')}</div>
      <small>Tippe auf eine Kategorie für Details. Diese Vorschläge ändern deine Liste nicht.</small>
    </section>`
  }
  function repeats() {
    if (!data.repeats.length) return ''
    const options = data.repeats.map((r, i) =>
      `<label class="coach-repeat"><input type="checkbox" value="${i}">
      <span class="grow"><b>${e(r.name)}</b><small>${r.count} gleiche Positionen · ${label(r.shop)} · ${date(r.observed)}</small></span>
      <b>${money(r.cents)}</b></label>`)
    return `<section class="card pad stack" id="coachRepeats">
      <h2>Wie viel brauchst du wirklich?</h2>
      <p class="small">Diese Artikel waren mehrfach auf demselben Bon. Falls du noch Vorrat hast, markiere, wovon du beim nächsten Mal eine Position weniger kaufen würdest.</p>
      <div>${options.slice(0, 3).join('')}${options.length > 3 ? `<details><summary>Weitere ${options.length - 3} anzeigen</summary>${options.slice(3).join('')}</details>` : ''}</div>
      <div class="spread wrap"><b>Deine Auswahl</b><strong id="coachScenario" aria-live="polite">${money(0)}</strong></div>
      <small>Rechenbeispiel mit den bezahlten Preisen. Deine Liste bleibt unverändert. Diese Beträge können sich mit den Spartipps überschneiden.</small>
    </section>`
  }
  function tip(t, i) {
    const { receipt: r, alternative: a, history: h, season: s } = t
    const saved = data.rules.some((x) => x.shop === r.shop && x.name === r.name && x.target === a?.name)
    return `<article class="card pad stack coach-tip">
      <div class="spread wrap">${shop(r.shop)}<small>Bon vom ${date(r.observed)}</small></div>
      <div><h3>${e(r.name)}</h3><span class="small">${qty(r)} · bezahlt ${money(r.cents)}${a ? ' · ' + money(r.unit_cost) + '/' + e(a.base) : ''}</span></div>
      ${
        a
          ? `<div class="coach-swap stack"><strong>${money(a.saving)} weniger</strong>
        <b>${e(a.name)}</b>
        <span>${a.packs} × ${qty(a)} zu ${money(a.cents)}<br>Heute ${money(a.total)} · ${money(a.per)}/${e(a.base)}</span>
        ${r.extra > 0 ? `<small>${r.extra} ${e(r.unit)} mehr als auf dem Bon. Prüfe, ob du die ganze Menge brauchst.</small>` : ''}
        <small>${source(a)} · Stand ${date(a.observed)}${a.valid_to ? ' · bis ' + date(a.valid_to) : ''}</small></div>
        ${saved ? `<b class="row">${ic('check')}Sparregel aktiv</b>` : `<button class="btn primary full" data-rule="${i}">${ic('bookmark')}Sparregel speichern</button>`}
        <small>Gilt bei ${label(r.shop)} für das bisherige Produkt und seine Produktgruppe. Nur solange der Ersatz in der Vergleichsmenge höchstens ${money(a.total)} kostet. Bitte Sorte und Zutaten prüfen.</small>`
          : ''
      }
      ${h ? `<p class="coach-history">${h.percent} % über dem früheren Preis. Du hast ${money(h.actual)}/${e(h.base)} bezahlt. Der Median der Tagesbestpreise bei ${label(r.shop)} war ${money(h.typical)}/${e(h.base)} an ${h.days} erfassten Tagen in den 90 Tagen vor dem Kauf.</p>` : ''}
      ${t.option ? `<div class="coach-swap stack">
        <strong>${money(t.option.saving)} weniger bei Variantenwechsel</strong>
        <b>${e(t.option.name)}</b>
        <span>${t.option.packs} × ${qty(t.option)} für ${money(t.option.total)}</span>
        <small>${e(t.option.caution)} ${source(t.option)} · Stand ${date(t.option.observed)}</small></div>` : ''}
      ${seasonal(s)}
    </article>`
  }
  function tips() {
    const categories = data.categories.filter((r) => data.tips.some((t) => t.receipt.category === r.id))
    return `<section class="stack" id="coachTips">
      <h2>Deine Spartipps</h2>
      ${categories.length > 1 ? select('tipCategory', categoryOptions('Alle Tipps', categories), tipCategory, 'id="coachTipCategory" aria-label="Spartipps nach Kategorie"') : ''}
      ${
        !data.tips.length
          ? '<p class="small">Kein belegbarer Preisvorteil oder Saisonhinweis für diese Auswahl. Prüfe deine Vorräte vor dem Einkauf.</p>'
          : '<div id="coachTipRows" class="stack"></div>'
      }
    </section>`
  }
  function drawTips(category, jump = false) {
    const container = $('#coachTipRows')
    if (!container) return
    const pairs = data.tips.map((t, i) => [t, i])
    const matches = pairs.filter(([t]) => t.receipt.category === category)
    const visible = matches.length ? matches : pairs
    tipCategory = matches.length ? category : ''
    if ($('#coachTipCategory')) $('#coachTipCategory').value = tipCategory
    const cards = (rows) => rows.map(([t, i]) => tip(t, i)).join('')
    container.innerHTML =
      cards(visible.slice(0, 4)) +
      (visible.length > 4
        ? `<details><summary>Weitere ${visible.length - 4} Tipps anzeigen</summary><div class="stack">${cards(visible.slice(4))}</div></details>`
        : '')
    container.querySelectorAll('[data-rule]').forEach((b) => {
      const { receipt, alternative } = data.tips[Number(b.dataset.rule)]
      b.onclick = () =>
        update(b, () =>
          api('coach/rules', 'POST', {
            line_id: receipt.id,
            offer_id: alternative.id,
            total: alternative.total,
          }),
        )
    })
    if (jump) $('#coachTips').scrollIntoView({ block: 'start' })
  }
  async function showLines(category) {
    const group = data.categories.find((r) => r.id === category)
    if (!group) return
    const query = new URLSearchParams({ month: data.month, category })
    if (batch) query.set('batch', batch)
    show(group.label, '<div id="coachLines" aria-busy="true">Positionen werden geladen …</div>')
    const container = $('#coachLines')
    let result
    try {
      result = await api('coach/lines?' + query)
    } catch (err) {
      container.textContent = err.message
      container.removeAttribute('aria-busy')
      return
    }
    if (!modal.open || !container.isConnected) return
    const choices = categoryOptions('Automatisch', data.categories)
    container.innerHTML = `<div class="spread wrap"><b>${positions(result.items.length)}</b><b>${money(group.spent)}</b></div>
      <p class="small">Tippe auf einen Artikel, um ihn umzusortieren. Die Auswahl gilt in diesem Laden für alle bisherigen und neuen Bons mit demselben Produktnamen.</p>
      ${result.items
        .map(
          (item, index) => `<details class="coach-line">
        <summary>
          <span class="grow"><b>${e(item.name)}</b>
          <small>${qty(item)} · ${label(item.shop)} · ${date(item.observed)}${item.manual ? ' · Manuell' : ''}</small></span>
          <b class="money">${money(item.cents)}</b>${ic('chevron-down')}
        </summary>
        <form data-line="${index}">
          <label>Kategorie für ${e(item.name)}${select('category', choices, item.manual ? category : '')}</label>
          ${submit('Zuordnung speichern')}
        </form>
      </details>`,
        )
        .join('')}`
    container.removeAttribute('aria-busy')
    container.querySelectorAll('form').forEach((form) => {
      const item = result.items[Number(form.dataset.line)]
      submitOnce(form, async () => {
        const category = form.elements.category.value
        await api('coach/category', 'PUT', { line_id: item.id, category })
        if (form.isConnected && modal.open) modal.close()
        if (page === 'coach') {
          tipCategory = ''
          await render()
          toast(category ? 'Kategorie gespeichert.' : 'Automatische Zuordnung aktiv.')
        }
      })
    })
  }
  function upcoming() {
    const rows = data.next.advice
    return rows.length
      ? `<section class="card pad stack">
      <h2>Beim nächsten Einkauf</h2>
      <small>${titles[data.next.list]} · offene Positionen</small>
      ${rows
        .map(
          (r) => `<div class="coach-next"><b>${e(r.name)}</b>
        ${r.rule ? `<p>Deine Sparregel wählt ${e(r.rule)}.</p>` : ''}
        ${r.recent ? `<p>Am ${date(r.recent)} gekauft. Prüfe vor dem Nachkauf deinen Vorrat.</p>` : ''}
        ${r.extra ? `<p>Die Packungen enthalten ${r.extra} ${e(r.unit)} mehr als geplant. Vergleiche kleinere Packungen oder Offenverkauf.</p>` : ''}
        ${seasonal(r.season)}</div>`,
        )
        .join('')}
      ${btn('nav:list', 'shopping-basket', 'Einkauf öffnen', 'soft full')}
    </section>`
      : ''
  }
  function rules() {
    return !data.rules.length
      ? ''
      : `<section class="card pad stack" id="coachRules"><h2>Deine Sparregeln</h2>
    ${data.rules
      .map(
        (
          r,
        ) => `<div class="coach-next"><b>${e(r.name)}</b><p>${label(r.shop)} · ${e(r.target)}</p><small>Für ${qty(r)} bis ${money(r.ceiling)}.</small>
      <button class="btn soft full" data-clear-rule="${r.id}">${ic('trash')}Regel entfernen</button></div>`,
      )
      .join('')}
    <small>Regeln wirken auch auf Orbit-Listen und passende Lieferangebote. Ein günstigerer gleichwertiger Treffer hat Vorrang. Löschst du den Quellbon, entfällt die Regel.</small></section>`
  }
  function goals() {
    const input = (key, label, value) =>
      field(
        key,
        label,
        value ? value / 100 : '',
        'number',
        'step="0.01" min="0" max="100000" inputmode="decimal" placeholder="Kein Ziel"',
      )
    show(
      'Monatsziele',
      `<form class="stack" id="budgetForm">
    <p class="small">Freiwillige Ziele in CHF für jeden Monat. Setze ein Feld auf 0 oder lass es leer, um das Ziel zu entfernen.</p>
    ${input('total', 'Gesamter Einkauf', data.stats.goal)}
    <h3>Nach Kategorie</h3>
    ${data.categories.map((c) => input(c.id, c.label, c.goal)).join('')}
    <small>Die Ziele sind unabhängig voneinander. Der Coach rechnet sie für angefangene Monate tageweise um.</small>
    ${submit('Ziele speichern')}</form>`,
    )
    submitOnce($('#budgetForm'), async (ev) => {
      const values = new FormData(ev.target)
      const cents = (k) => Math.round(Number(values.get(k)) * 100)
      const categories = Object.fromEntries(data.categories.map((c) => [c.id, cents(c.id)]))
      await api('coach/goals', 'PUT', { total: cents('total'), categories })
      modal.close()
      await render()
      toast('Monatsziele gespeichert.')
    })
  }
  async function update(button, fn) {
    button.disabled = true
    try {
      await fn()
      if (page === 'coach') await reload()
      toast('Sparregeln aktualisiert.')
    } catch (err) {
      toast(err.message)
    } finally {
      button.disabled = false
    }
  }
  async function render() {
    const current = ++version
    if (!$('#coachRoot')) root.innerHTML = '<div class="busy">Bons werden verglichen …</div>'
    const query = new URLSearchParams()
    if (month) query.set('month', month)
    if (batch) query.set('batch', batch)
    let result
    try {
      result = await api('coach' + (query.size ? '?' + query : ''))
    } catch (err) {
      if (page !== 'coach' || current !== version) return
      if (batch) {
        // A deleted receipt must not leave the coach stuck on an invalid selection.
        batch = null
        toast('Der einzelne Bon konnte nicht geladen werden. Die Monatsansicht wird geöffnet.')
        return render()
      }
      if (!$('#coachRoot')) root.innerHTML = note(e(err.message))
      else {
        month = data.month
        batch = data.batch
        $('#coachMonth').value = month
        if ($('#coachBatch')) $('#coachBatch').value = batch ?? ''
      }
      throw err
    }
    if (page !== 'coach' || current !== version) return
    data = result
    month = data.month
    batch = data.batch
    root.innerHTML = `<div id="coachRoot">
      <div class="spread wrap heading"><h1>Einkaufscoach</h1>${select('month', Object.fromEntries(data.months.map((m) => [m, monthText(m)])), month, 'id="coachMonth" aria-label="Auswertungsmonat"')}</div>
      <div class="coach-columns">
      <div class="stack">
        ${overview()}
        ${data.receipts ? expenses() : ''}
        ${trend()}
        ${rules()}
        ${btn('nav:docs', 'receipt-text', 'Kassenbon erfassen', 'soft full')}
      </div>
      <div class="stack">
        ${
          data.receipts
            ? potential() + optionalSavings() + tips() + repeats()
            : empty(
                'Noch kein Bon für diesen Monat',
                'Bestätige beim Import Produkt, Menge und bezahlten Gesamtpreis. Dann kann der Coach konkrete Alternativen berechnen.',
                btn('nav:docs', 'receipt-text', 'Ersten Bon erfassen', 'primary'),
              )
        }
        ${upcoming()}
        <details class="card pad coach-help"><summary>So prüft der Coach</summary><p>Die App vergleicht den bezahlten Zeilenbetrag mit ganzen Packungen. Sie ignoriert bedingte Aktionen und unklare Mengen. Markennamen und Saisonangaben allein belegen keinen Preisunterschied.</p>
        <p>${link('https://www.konsumentenschutz.ch/online-ratgeber/so-muessen-preise-im-laden-und-online-angegeben-werden/', 'Grundpreise')} · ${link('https://www.savefood.ch/de/das-kannst-du-tun/einkaufsplanung.html', 'Einkaufsplanung')} · ${link('https://budgetberatung.ch/budget-umsetzen', 'Budget pro Woche')} · ${link('https://www.schweizerbauern.ch/saisonkalender/', 'Schweizer Saisonkalender')}</p>
        </details>
      </div></div></div>`
    const choose = (value, selected = null) => {
      setMonth(value, selected)
      render().catch((err) => toast(err.message))
    }
    $('#coachMonth').onchange = (ev) => choose(ev.target.value)
    if ($('#coachBatch')) $('#coachBatch').onchange = (ev) => choose(month, Number(ev.target.value) || null)
    if ($('#coachWholeMonth')) $('#coachWholeMonth').onclick = () => choose(month)
    if ($('#coachGoals')) $('#coachGoals').onclick = goals
    if ($('#coachRepeats')) $('#coachRepeats').onchange = () => {
      const difference = $$('#coachRepeats input:checked').reduce((n, el) => n + data.repeats[el.value].cents, 0)
      $('#coachScenario').textContent = money(difference)
    }
    if ($('#coachTrendCategory'))
      $('#coachTrendCategory').onchange = (ev) => {
        trendCategory = ev.target.value
        drawTrend($('#coachBars [aria-pressed="true"]')?.dataset.trendMonth)
      }
    drawTrend()
    drawTips(tipCategory)
    if ($('#coachTipCategory')) $('#coachTipCategory').onchange = (ev) => drawTips(ev.target.value)
    $$('#coachRoot [data-tip-category]').forEach((b) => {
      b.onclick = () => drawTips(b.dataset.tipCategory, true)
    })
    if ($('#coachBest')) $('#coachBest').onclick = () => drawTips('', true)
    $$('#coachAmounts [data-category]').forEach((b) => {
      b.onclick = () => showLines(b.dataset.category).catch((err) => toast(err.message))
    })
    $$('[data-jump]').forEach(
      (b) => (b.onclick = () => $('#' + b.dataset.jump)?.scrollIntoView({ block: 'start' })),
    )
    $$('[data-clear-rule]').forEach(
      (b) => (b.onclick = () => update(b, () => api('coach/rules/' + b.dataset.clearRule, 'DELETE'))),
    )
  }
  return { render, setMonth }
})()
