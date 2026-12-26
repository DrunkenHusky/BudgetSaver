'use strict'

// Separate evidence for whole baskets, manual switches and personal buying habits.
const coachMarket = (() => {
  const quotes = (i, flexible) => (flexible ? { ...i.quotes, ...i.variants } : i.quotes)
  const signed = (n) => (n === 0 ? 'gleich teuer' : money(Math.abs(n)) + (n > 0 ? ' weniger' : ' mehr'))
  const count = (n, total) => e(n) + ' von ' + e(total)
  const lines = (n, total) => count(n, total) + (total === 1 ? ' Zeile' : ' Zeilen')
  const unit = (v) => money(v.per) + '/' + e(v.base)
  const labelFor = (data, key) => e(data.categories.find((c) => c.id === key)?.label)
  const pricesFor = (i, q) => `<div class="cm-offer">
      <div class="spread wrap">${shop(q.shop)}<b>${money(q.total)}</b></div>
      <b>${e(q.name)}</b><small>${e(q.packs)} × ${qty(q)} zu ${money(q.cents)} · ${unit(q)}</small>
      ${q.brand ? `<small>Eigenmarke · ${e(q.brand)}</small>` : ''}
      ${q.extra ? `<small>Mehrmenge · ${e(q.extra)} ${e(i.unit)}</small>` : ''}
      ${q.caution ? `<small class="cm-caution">Variante · ${e(q.caution)}</small>` : ''}
      <small>${source(q)} · ${date(q.observed)} · ${signed(q.saving)}</small>
    </div>`
  const bought = (i) => `<div class="spread wrap"><b>${e(i.name)}</b><b>${money(i.cents)}</b></div>
    <small>${label(i.shop)} · ${date(i.observed)} · ${qty(i)}${i.count > 1 ? ' · ' + e(i.count) + ' Bonzeilen zusammen' : ''}</small>`
  function details(title, list, offers, intro = '', id = 'marketItems') {
    const rows = list.map((i) => {
      const selected = offers(i)
      return `<section class="cm-line">${bought(i)}
        ${selected.length ? selected.map((o) => pricesFor(i, o)).join('') : `<small>${e(i.reason || 'Bei diesem Händler fehlt ein passender Vergleichspreis.')}</small>`}
      </section>`
    })
    show(
      title,
      `<div class="cm-rows" id="${id}">${intro}
      ${rows.slice(0, 10).join('')}${rows.length > 10 ? `<details><summary>Weitere ${rows.length - 10} Artikelgruppen</summary>${rows.slice(10).join('')}</details>` : ''}
      </div>`,
      true,
    )
  }
  function market(data) {
    return `<section class="card pad stack" id="coachMarket">
      <div class="spread"><h2>Sechs Läden im Vergleich</h2>${sq('refresh', 'refresh-cw', 'Preise aktualisieren')}</div>
      ${data.batch ? '<label class="cm-check"><input type="checkbox" id="marketHistory">Preise vom Einkaufstag</label>' : '<small>Wähle oben einen einzelnen Bon, um auch am Einkaufstag erfasste Preise zu sehen.</small>'}
      <label class="cm-check"><input type="checkbox" id="marketVariants">Auch andere Varianten einrechnen</label>
      <div class="stack" id="marketBody" aria-live="polite"></div>
    </section>`
  }
  function measure(data, m, flex, archive) {
    const summary = flex ? m.flexible : m.strict
    const stores = [...summary.shops].sort((a, b) => b.matched - a.matched || a.subtotal - b.subtotal)
    const ranges = stores
      .map((s) => {
        const best = summary.winners.includes(s.shop)
        return `<button class="cm-store ${best ? 'cm-winner' : ''}" data-market-shop="${e(s.shop)}">
        ${logo(s.shop)}<span class="grow"><b>${label(s.shop)}</b>
        <small>${count(s.matched, m.positions)}${s.variants ? ' · davon ' + s.variants + (s.variants === 1 ? ' Variante' : ' Varianten') : ''}</small>
        <progress max="${m.positions}" value="${s.matched}" aria-label="Abdeckung ${label(s.shop)}"></progress></span>
        <span class="cm-price"><b>${money(s.subtotal)}</b>
        <small>${!s.matched ? 'Offen' : s.missing || m.incomplete ? 'Teilbetrag' : best ? 'Günstigster voller Korb' : 'Vollständig'}</small></span>
        ${ic('chevron-right')}</button>`
      })
      .join('')
    const savings = Object.entries(m.opportunities)
      .filter(([, n]) => n > 0)
      .sort((a, b) => b[1] - a[1])
    const alternatives = m.items.filter((i) => i.private)
    const switches = Object.entries(m.switches).sort((a, b) => b[1] - a[1])
    const shifts = switches.reduce((sum, [, v]) => sum + v, 0)
    const common = summary.common
      ? `<details><summary>Bei allen sechs verfügbar · ${summary.common} ${summary.common === 1 ? 'Zeile' : 'Zeilen'}</summary>
      <small>Diese identischen Bedarfe haben auf dem Bon ${money(summary.common_paid)} gekostet.</small>
      ${[...stores]
        .sort((a, b) => a.common - b.common)
        .map((s) => `<div class="spread">${shop(s.shop)}<b>${money(s.common)}</b></div>`)
        .join('')}</details>`
      : ''
    return `<div class="cm-review"><span class="small">${archive ? 'Stand am Einkaufstag' : 'Heute gültig'} · ${date(m.day)}</span>
      <strong id="coachCoverage">${lines(summary.covered, m.positions)} vergleichbar</strong>
      <small>Mindestens ein Angebot je Treffer. ${m.incomplete ? 'Abweichung vom Bonbetrag. Prüfe die erfassten Zeilen, bevor du Körbe vergleichst.' : summary.complete < 2 ? 'Für eine Rangfolge braucht es mindestens zwei vollständige Körbe.' : 'Nur vollständige Körbe werden verglichen.'}</small></div>
      <div id="coachStores">${ranges}</div>
      <small>Tippe auf einen Laden für die passenden Bonzeilen. Teilbeträge decken unterschiedliche Artikel ab. ${flex ? 'Andere Sorten und Grössen sind einbezogen. Bitte einzeln prüfen.' : 'Verglichen werden ganze Packungen mit passenden Merkmalen.'} Ohne Fahrtkosten. Filialpreise können abweichen.</small>
      ${common}
      <button class="btn full" id="marketOpen">Offene Positionen · ${m.positions - summary.covered}</button>
      <div class="cm-review">
        <b>Hier hast du gut eingekauft</b>
        ${m.discounts ? `<p>${money(m.discounts)} bereits abgezogen. Diese Rabatte stecken im Bonbetrag.</p>` : m.promo_lines ? `<p>${m.promo_lines} Aktionszeilen auf dem Bon.</p>` : ''}
        <small>Bonpreis und Grundpreis mindestens so günstig wie die erfassten vergleichbaren Angebote aus zwei oder mehr Läden. Kein garantierter Marktbestpreis.</small>
        <button class="btn full" id="marketGood" ${!m.good ? 'disabled' : ''}>${m.good ? m.good + (m.good === 1 ? ' günstige Bonzeile ansehen' : ' günstige Bonzeilen ansehen') : 'Noch keine belegten Treffer'}</button>
      </div>
      ${
        savings.length
          ? `<div><h3>Günstiger in den sechs Läden</h3>
        <small>Preisvorteil je Kategorie bei gezieltem Wechsel einzelner Artikel. Pro Bedarf zählt nur der günstigste passende Treffer. Ohne andere Varianten und ohne Fahrtkosten.</small>
        ${savings.map(([k, v]) => `<button class="cm-action" data-market-saving="${e(k)}"><b>${labelFor(data, k)}</b><b>${money(v)}</b>${ic('chevron-right')}</button>`).join('')}</div>`
          : ''
      }
      <button class="btn full" id="marketPrivate" ${alternatives.length ? '' : 'disabled'}>Günstigere Eigenmarken · ${alternatives.length}</button>
      ${shifts ? `<div class="stack"><h3>Sortenwechsel im selben Laden</h3>
        ${switches.map(([k, v]) => `<button class="cm-action" data-market-switch="${e(k)}"><b>${labelFor(data, k)}</b><b>${money(v)}</b>${ic('chevron-right')}</button>`).join('')}
        <button class="btn full" id="marketSwitches">Alle Wechsel · bis zu ${money(shifts)}</button></div>` : ''}
      <small>Eigenmarken und Sortenwechsel bitte einzeln prüfen. Dieselben Artikel können auch in den übrigen Spartipps vorkommen. Beträge nicht addieren.</small>`
  }
  function actions(data, m, flex) {
    const list = m.items
    const all = (i) => Object.values(quotes(i, flex)).sort((a, b) => a.total - b.total)
    const best = (i) => Object.values(i.quotes).sort((a, b) => a.total - b.total)[0]
    const privateItems = list.filter((i) => i.private).sort((a, b) => b.private.saving - a.private.saving)
    $('#marketPrivate').onclick = () =>
      details(
        'Günstigere Eigenmarken',
        privateItems,
        (i) => [i.private],
        note(
          'Je Artikelgruppe die günstigste erkannte andere Eigenmarke. Packungsgrösse, Zutaten und Sortiment prüfen.',
        ),
      )
    $('#marketOpen').onclick = () => {
      const open = list.filter((i) => !all(i).length)
      details(
        'Offene Positionen',
        open,
        () => [],
        note(
          open.length
            ? 'Fehlende Preise zählen nie als null. Prüfe die Mengen und die verfügbaren Kataloge.'
            : 'Zu jeder Zeile liegt mindestens ein Angebot vor.',
        ),
      )
    }
    $('#marketGood').onclick = () =>
      details(
        'Gut eingekauft',
        list.filter((i) => i.good),
        (i) => Object.values(i.quotes).sort((a, b) => a.total - b.total),
      )
    if ($('#marketSwitches')) {
      const showSwitches = (category) => {
        const choice = (i) => i.variants[i.shop]
        const options = list
          .filter((i) => (!category || category === i.category) && choice(i)?.saving > 0)
          .sort((a, b) => choice(b).saving - choice(a).saving)
        details(
          'Andere Varianten',
          options,
          (i) => [choice(i)],
          note(
            `Mit allen gezeigten Wechseln kosten die erfassten Zeilen ${money(m.paid - options.reduce((n, i) => n + choice(i).saving, 0))} statt ${money(m.paid)}. Gleiche Zeilen auf jedem Bon sind zusammengefasst. Die übrigen Bonpreise bleiben unverändert.`,
          ),
        )
      }
      $('#marketSwitches').onclick = () => showSwitches()
      $$('[data-market-switch]').forEach((b) => (b.onclick = () => showSwitches(b.dataset.marketSwitch)))
    }
    $$('[data-market-saving]').forEach(
      (b) =>
        (b.onclick = () => {
          const choices = list.filter((i) => i.category === b.dataset.marketSaving && best(i)?.saving > 0)
          details(
            'Passende Alternativen',
            choices.sort((a, b) => best(b).saving - best(a).saving),
            (i) => [best(i)],
          )
        }),
    )
    $$('[data-market-shop]').forEach(
      (b) =>
        (b.onclick = () => {
          const key = b.dataset.marketShop
          const s = (flex ? m.flexible : m.strict).shops.find((s) => s.shop === key)
          const offer = (i) => quotes(i, flex)[key]
          const hits = list.filter(offer)
          const missing = list.filter((i) => !offer(i))
          const intro = s.matched
            ? `<div class="cm-review"><b>${lines(s.matched, m.positions)} · ${money(s.subtotal)}</b><p>Auf dem Bon für genau diese Zeilen ${money(s.paid)}. Bei ${label(key)} wären das ${signed(s.paid - s.subtotal)}.</p>
          <small>${s.missing ? s.missing + (s.missing === 1 ? ' Zeile fehlt im Betrag.' : ' Zeilen fehlen im Betrag.') : 'Alle erfassten Zeilen abgedeckt.'} Preisstand ${date(m.day)}.</small></div>`
            : note('Für diesen Laden fehlen passende Preise. Das ist keine Aussage über den Lagerbestand.')
          details(
            D.shops[key],
            [...hits, ...missing],
            (i) => (offer(i) ? [offer(i)] : []),
            intro,
            'marketShopRows',
          )
        }),
    )
  }
  function family(data) {
    const f = data.family
    const habit = (h) => `<article class="cm-line">
      <div class="spread wrap"><b>${e(h.name)}</b>${shop(h.shop)}</div>
      ${h.frequent ? `<p>An ${e(h.days)} Tagen gekauft, bisher meist an ${e(h.typical_days)}. Prüfe vor dem Nachkaufen, was noch da ist.</p>` : ''}
      ${h.expensive ? `<p>Du hast ${unit(h)} bezahlt. In früheren Monaten waren es meist ${money(h.typical_per)}/${e(h.base)}. Vergleiche vor dem nächsten Einkauf den Grundpreis.</p>` : ''}
      <small>Ausgaben im gewählten Monat ${money(h.spent)} · Median aus ${h.months} früheren Monaten ${money(h.typical_spent)}</small>
    </article>`
    const deal = (d) => `<article class="cm-line">
      <div class="spread wrap"><b>${e(d.name)}</b>${shop(d.shop)}</div>
      <div class="cm-review"><b>Zielpreis ${money(d.target)}/${e(d.base)}</b>
        <small>Normal meist ${money(d.regular)} · bezahlt ${money(d.paid)} · heute ${money(d.current)} je ${e(d.base)}</small>
        ${d.active ? '<b>Aktion zum Zielpreis oder günstiger</b>' : ''}
      </div>
      <small>${d.episodes} getrennte Aktionen · zuletzt ${date(d.last)}${d.interval_days ? ' · typischer Abstand ' + e(d.interval_days) + ' Tage' : ''}. Keine Vorhersage.</small>
      ${d.stock ? `<p>Falls der Vorrat leer ist, höchstens ${d.stock.packs} × ${e(d.stock.pack)} ${e(d.stock.base)} für zusammen ${money(d.stock.price)} einplanen. Grundlage sind drei frühere Monate abzüglich der letzten Käufe.</p>` : ''}
      ${d.storage_hint ? `<small>${e(d.storage_hint)}</small>` : ''}
    </article>`
    return `<section class="card pad stack" id="coachFamily">
      <h2>So kauft ihr als Familie ein</h2>
      <small>Für diese Produkte zählt der gesamte ausgewählte Monat. Vergleich mit bis zu fünf früheren Monaten eures Haushalts.</small>
      ${f.habits.length ? f.habits.map(habit).join('') : `<p>${f.months < 3 ? 'Bisher ' + f.months + ' frühere Monate mit Bons. Für einen Trend braucht es denselben Artikel im selben Laden in drei früheren Monaten.' : 'Bei ausreichend dokumentierten Produkten gibt es keine auffälligen Mehrkäufe oder Grundpreise.'}</p>`}
      <h3>Aktionen und Vorrat</h3>
      ${f.deals.length ? f.deals.map(deal).join('') : '<p>Noch keine wiederkehrenden Aktionen belegt. Der Coach prüft die letzten 180 Tage auf mindestens zwei durch Normalpreise getrennte Angebotsphasen.</p>'}
      <details><summary>Wann wird ein Hinweis angezeigt?</summary>
        <p>Ab 15 % höherem Grundpreis oder mindestens zwei zusätzlichen Kauftagen und 50 % mehr Kauftagen als üblich. Fehlende Bons können den Vergleich verzerren.</p>
        <p>Der Zielpreis beruht auf beobachteten Aktionen. Für Vorräte zählt die bisherige Kaufmenge. Vor dem Kauf Bestand, Haltbarkeit und Platz prüfen.</p>
      </details>
    </section>`
  }
  function functional() {
    return `<section class="card pad stack" id="coachFunctional">
      <h2>Andere Produkte mit KI prüfen</h2>
      <p>Passt für das Rezept auch ein anderes Produkt? Der Coach sucht günstigere Möglichkeiten im selben Laden, etwa Hörnli anstelle von Fusilli.</p>
      ${
        D.smart.enabled
          ? `<small>Beim Tippen gehen allgemeine Produktbegriffe und mögliche Alternativen an ${e(D.smart.model)}. Pro Anfrage bis zu zwölf Artikel. Das kann kosten. Bontext, Bilder, Preise und Mengen bleiben lokal.</small>
        <div id="coachAIResults" class="stack"></div>
        <small id="coachAIStatus" role="status"></small>
        <button class="btn primary full" id="coachAI">${ic('sparkles')}Begriffe senden und prüfen</button>`
          : `<small>Die KI lässt sich in «Produktsuche &amp; Haushalt» freigeben. Die übrigen Vergleiche funktionieren ohne KI.</small>${btn('household', 'sparkles', 'Produktsuche & Haushalt', 'soft full')}`
      }
    </section>`
  }
  function bind(data) {
    const body = $('#marketBody')
    if (!body) return
    const history = $('#marketHistory'),
      variants = $('#marketVariants')
    let archive,
      offset = 0,
      checked = 0
    function draw() {
      if (!body.isConnected) return
      const past = Boolean(history?.checked && archive)
      const report = past ? archive : data.market
      body.innerHTML = measure(data, report, variants.checked, past)
      actions(data, report, variants.checked)
    }
    draw()
    variants.onchange = draw
    if (history)
      history.onchange = async () => {
        if (history.checked && !archive) {
          history.disabled = true
          variants.disabled = true
          body.innerHTML = '<small>Archiv wird geprüft …</small>'
          try {
            archive = await api(
              'coach/archive?' + new URLSearchParams({ month: data.month, batch: data.batch }),
            )
          } catch (err) {
            history.checked = false
            if (body.isConnected) toast(err.message)
          } finally {
            history.disabled = false
            variants.disabled = false
          }
        }
        draw()
      }
    const ai = $('#coachAI')
    if (ai)
      ai.onclick = async () => {
        if (ai.disabled) return
        const message = $('#coachAIStatus'),
          list = $('#coachAIResults')
        ai.disabled = true
        message.textContent = 'Produktarten werden verglichen …'
        try {
          const result = await api('coach/suggestions', 'POST', {
            confirm: true,
            month: data.month,
            batch: data.batch,
            offset,
          })
          if (!ai.isConnected) return
          if (result.status === 'off') throw Error('Bitte die KI in den Haushaltseinstellungen freigeben.')
          checked += result.checked
          list.insertAdjacentHTML(
            'beforeend',
            result.suggestions
              .map(
                ({ receipt, option }) =>
                  `<article class="cm-line">${bought(receipt)}${pricesFor(receipt, option)}</article>`,
              )
              .join(''),
          )
          message.textContent = checked
            ? checked +
              ' geprüft · ' +
              list.children.length +
              ' Vorschläge. Bitte Zutaten und Eignung selbst prüfen. Keine automatische Übernahme.'
            : 'Keine weiteren passenden, günstigeren Kandidaten mit eindeutiger Menge verfügbar.'
          if (result.limited) {
            offset = result.next_offset
            ai.textContent = 'Weitere Begriffe senden und prüfen'
          } else {
            ai.hidden = true
          }
        } catch (err) {
          message.textContent = err.message
        } finally {
          ai.disabled = false
        }
      }
  }
  return { market, family, functional, bind }
})()
