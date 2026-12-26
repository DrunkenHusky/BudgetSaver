'use strict'

const coachView = (() => {
  let month,
    version = 0,
    data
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
  function overview() {
    const r = data.stats
    const remaining = r.goal - r.spent
    const comparison =
      r.previous != null && data.receipts
        ? `<small>${amount(r.spent - r.previous)} zum Vergleichszeitraum bis ${date(data.previous_end)}</small>`
        : ''
    return `<section class="coach-total card pad stack">
      <div class="spread wrap"><span class="row">${ic('receipt-text')}Erfasste Ausgaben</span><span class="pill">${data.receipts} ${data.receipts === 1 ? 'Bon' : 'Bons'}</span></div>
      <strong id="coachSpent">${money(r.spent)}</strong>
      ${
        r.goal
          ? `<div class="stack coach-progress"><progress max="${r.goal}" value="${r.spent}"></progress>
        <b>${money(Math.abs(remaining))} ${remaining >= 0 ? 'bis zum Monatsziel' : 'über Monatsziel'}</b>
        <small>${money(r.goal)} im Monat · rund ${money(data.weekly)} pro Woche</small></div>`
          : ''
      }
      ${comparison}
      <small>Bestätigte Bons bis ${date(data.end)}. Fehlende Belege können den Vergleich verzerren.</small>
      ${data.duplicates.map((r) => note(e(label(r.shop)) + ' · ' + date(r.day) + ' · ' + r.count + ' identische Bons. Bitte unter Belege prüfen. Alle sind eingerechnet.')).join('')}
      <button class="btn full" id="coachGoals">${ic('sliders-horizontal')}${r.goal ? 'Budget anpassen' : 'Budgetziele setzen'}</button>
      ${data.receipts || data.rules.length ? `<div class="coach-jump">${data.receipts ? '<button data-jump="coachAmounts">Ausgaben</button><button data-jump="coachTips">Spartipps</button>' : ''}${data.rules.length ? '<button data-jump="coachRules">Regeln</button>' : ''}</div>` : ''}
    </section>`
  }
  function expenses() {
    const max = Math.max(...data.categories.map((r) => Math.max(r.spent, r.goal)), 1)
    return `<section class="card pad stack" id="coachAmounts">
      <h2>Wohin geht das Geld?</h2>
      ${data.categories
        .filter((r) => r.spent || r.goal)
        .map((r) => {
          const delta = r.difference
          const comp =
            delta != null
              ? `${money(Math.abs(delta))} ${delta > 0 ? 'über' : delta < 0 ? 'unter' : 'auf'} dem zeitanteiligen Ziel`
              : r.previous != null && r.spent
                ? amount(r.spent - r.previous) + ' zum Vormonatszeitraum'
                : ''
          return `<div class="coach-group">
          <div class="spread wrap"><b>${e(r.label)}</b><b>${money(r.spent)}</b></div>
          <progress max="${max}" value="${r.spent}" aria-label="${e(r.label)}" class="${delta > 0 ? 'over' : ''}"></progress>
          ${r.goal ? `<small>Monatsziel ${money(r.goal)}</small>` : ''}
          ${comp ? `<small class="${delta > 0 ? 'warn' : ''}">${comp}</small>` : ''}</div>`
        })
        .join('')}
      <small>Die Kategorien folgen dem Produkttitel. Ein tiefer Betrag kann an fehlenden Bons oder Vorräten liegen. Das Budget ist eine Orientierung, keine Empfehlung zum Mehrkauf.</small>
      <details><summary>Ausgaben je Laden</summary>${Object.entries(data.stores)
        .map(([id, n]) => `<div class="spread">${shop(id)}<b>${money(n)}</b></div>`)
        .join('')}</details>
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
      ${seasonal(s)}
    </article>`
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
    const result = await api('coach' + (month ? '?month=' + encodeURIComponent(month) : ''))
    if (page !== 'coach' || current !== version) return
    data = result
    month = data.month
    root.innerHTML = `<div id="coachRoot">
      <div class="spread wrap heading"><h1>Einkaufscoach</h1>${select('month', Object.fromEntries(data.months.map((m) => [m, monthText(m)])), month, 'id="coachMonth" aria-label="Auswertungsmonat"')}</div>
      <div class="coach-columns">
      <div class="stack">
        ${overview()}
        ${data.receipts ? expenses() : ''}
        ${rules()}
        ${btn('nav:docs', 'receipt-text', 'Kassenbon erfassen', 'soft full')}
      </div>
      <div class="stack">
        ${
          data.receipts
            ? `<section class="stack" id="coachTips"><h2>Deine Spartipps</h2>
          <p class="small">${data.tips.length ? 'Pro Produkt und Menge zählt der letzte Kauf. Verglichen wird mit heutigen Preisen im selben Laden. Die tatsächliche Ersparnis hängt von deiner nächsten Auswahl ab.' : 'Kein belegbarer Preisvorteil oder Saisonhinweis für diesen Monat. Prüfe deine Vorräte vor dem Einkauf.'}</p>
          ${data.tips.slice(0, 4).map(tip).join('')}${
            data.tips.length > 4
              ? `<details><summary>Alle ${data.tips.length} Tipps anzeigen</summary><div class="stack">${data.tips
                  .slice(4)
                  .map((r, i) => tip(r, i + 4))
                  .join('')}</div></details>`
              : ''
          }</section>`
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
    $('#coachMonth').onchange = (ev) => {
      month = ev.target.value
      render().catch((err) => toast(err.message))
    }
    $('#coachGoals').onclick = goals
    $$('[data-jump]').forEach(
      (b) => (b.onclick = () => $('#' + b.dataset.jump)?.scrollIntoView({ block: 'start' })),
    )
    $$('[data-rule]').forEach(
      (b) =>
        (b.onclick = () =>
          update(b, () => {
            const { receipt, alternative } = data.tips[Number(b.dataset.rule)]
            return api('coach/rules', 'POST', {
              line_id: receipt.id,
              offer_id: alternative.id,
              total: alternative.total,
            })
          })),
    )
    $$('[data-clear-rule]').forEach(
      (b) => (b.onclick = () => update(b, () => api('coach/rules/' + b.dataset.clearRule, 'DELETE'))),
    )
  }
  return {
    render,
    setMonth: (value) => {
      month = value
    },
  }
})()
