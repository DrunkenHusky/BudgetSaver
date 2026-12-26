'use strict'
const householdView = (() => {
  const preferences = [
    ['organic', 'hhOrganic', 'Bio'],
    ['swiss', 'hhSwiss', 'Schweiz'],
    ['private_label', 'hhPrivateLabel', 'Eigenmarken'],
  ]
  function toggle(id, name, title, icon, checked, disabled = false) {
    return `<label class="hh-toggle">
      ${ic(icon)}<span class="grow">${title}</span>
      <input id="${id}" name="${name}" type="checkbox" role="switch"
        ${checked ? 'checked' : ''} ${disabled ? 'disabled' : ''} aria-describedby="${id}Hint">
    </label>`
  }

  function providerFields(profile, provider) {
    const { configured, endpoint, models, default_model, embedding_model } = provider
    const protocol = provider.provider === 'anthropic' ? 'Anthropic Messages' : 'OpenAI Chat Completions'
    const available = !profile.model || models.includes(profile.model)
    const options = Object.fromEntries([
      ['', default_model ? 'Standard · ' + default_model : 'Serverstandard'],
      ...models.filter(Boolean).map((name) => [name, name]),
    ])
    return `<section class="hh-provider">
      ${toggle('hhEnabled', 'enabled', 'KI-Produktsuche', 'sparkles', configured && available && profile.enabled, !configured)}
      ${
        configured
          ? `<p class="small row gap6">${ic('server')}<span class="grow">${protocol} · ${e(endpoint)}</span></p>
        ${provider.needs_consent ? note('Die Freigabe fehlt für diesen Dienst. Prüfe die Adresse und aktiviere die KI-Suche bei Bedarf erneut.') : ''}
        ${available ? '' : note('Das bisherige Modell ist nicht mehr verfügbar. Wähle das Modell neu und aktiviere bei Bedarf die Suche.')}
        <label>Modell${select('model', options, profile.model, 'id="hhModel"')}</label>
        ${embedding_model ? `<p class="small">Ähnlichkeitssuche mit ${e(embedding_model)}</p>` : ''}`
          : ''
      }
      <p id="hhEnabledHint" class="small">${
        configured
          ? 'Bei Aktivierung erhält der Dienst nur Suchbegriffe und öffentliche Produkttitel. Belege, Adressen, PLZ, Shop-Kennungen und Vorlieben sind ausgenommen. API-Kosten sind möglich.'
          : 'Die KI-Suche ist aus. Richte Anthropic oder einen OpenAI-kompatiblen Dienst auf dem Server ein.'
      }</p>
      <details id="hhApi"><summary>${configured ? 'KI-Dienst testen oder wechseln' : 'KI-Dienst einrichten'}</summary>
        ${configured ? `<p class="small">Ein Test sendet einen festen Text ohne Einkaufsdaten an das ausgewählte Modell. Dabei können API-Kosten entstehen.</p>
        <button class="btn full" type="button" id="hhTest">Modell testen</button>
        <p class="small" id="hhResult" role="status"></p>` : ''}
        <p class="small">Setze in der privaten <code>.env</code> auf dem Server <code>AI_PROVIDER=anthropic</code> für Claude oder <code>AI_PROVIDER=openai</code> für Chat Completions. Hinterlege den Schlüssel in <code>AI_API_KEY</code> und bei einem Gateway die Basis-URL in <code>AI_BASE_URL</code>. Lege das Standardmodell mit <code>AI_MODEL</code> fest. Trenne weitere Modell-IDs in <code>AI_MODELS</code> mit Kommas. Erstelle danach den Container neu.</p>
      </details>
    </section>`
  }

  function preferencesFields(profile) {
    return `<section class="hh-preferences">
      <fieldset aria-describedby="hhLimit">
        <legend>Im Haushalt bevorzugt</legend>
        <div class="hh-options">${preferences
          .map(
            ([name, id, text]) =>
              `<label><input id="${id}" name="${name}" type="checkbox" ${profile[name] ? 'checked' : ''}>${text}</label>`,
          )
          .join('')}</div>
      </fieldset>
      <div class="hh-price">
        ${field(
          'max_premium',
          'Maximaler Aufpreis für Vorlieben (%)',
          profile.max_premium ?? 25,
          'number',
          'id="hhPremium" required inputmode="numeric" min="0" max="100" step="1" aria-describedby="hhLimit"',
        )}
        <p class="small" id="hhLimit">Basis ist das günstigste vergleichbare Angebot. Bei 0 % zählen Vorlieben nur bei gleichem Preis.</p>
      </div>
      ${field(
        'brands',
        'Lieblingsmarken',
        profile.brands.join(', '),
        'text',
        'id="hhBrands" placeholder="z. B. M-Budget, Prix Garantie" aria-describedby="hhLimit hhTerms"',
      )}
      ${field(
        'avoid',
        'Begriffe im Produkttitel ausschliessen',
        profile.avoid.join(', '),
        'text',
        'id="hhAvoid" placeholder="z. B. Erdnuss, Haselnuss" aria-describedby="hhTerms"',
      )}
      <p id="hhTerms" class="small">Mehrere Einträge mit Komma trennen. Rappen prüft nur den Titel. Bei Allergien immer die Zutatenliste lesen.</p>
    </section>`
  }

  function values(form, name) {
    const terms = form.elements[name].value
      .split(/[,;\n]/)
      .map((s) => s.trim())
      .filter(Boolean)
    const unique = [...new Set(terms)]
    if (unique.length > 50 || unique.some((term) => [...term].length > 80)) {
      form.elements[name].focus()
      const title = name === 'brands' ? 'Lieblingsmarken' : 'Ausgeschlossene Begriffe'
      throw Error(title + ' sind auf 50 Einträge mit je 80 Zeichen begrenzt.')
    }
    if (unique.some((term) => !/[\p{L}\p{N}]/u.test(term))) {
      form.elements[name].focus()
      throw Error('Jeder Begriff braucht mindestens einen Buchstaben oder eine Zahl.')
    }
    return unique
  }

  function bindMemory(form, entries) {
    const details = form.querySelector('#hhMemory')
    const status = form.querySelector('#hhStatus')
    const save = form.querySelector('#hhSave')
    const summary = details.querySelector('summary')
    const list = details.querySelector('.hh-list')
    function draw() {
      summary.textContent = 'Gemerkte Zuordnungen (' + entries.length + ')'
      list.innerHTML = entries.length
        ? entries
            .map(
              ({ query, product }, i) => `<div class="row">
            <div class="grow"><b>${e(query)}</b><small>${e(product)}</small></div>
            <button type="button" class="square ghost danger" data-forget="${i}"
              aria-label="Zuordnung für ${e(query)} löschen">${ic('trash')}</button>
          </div>`,
            )
            .join('') +
          '<button type="button" id="hhForgetAll" class="btn full danger">Alle Zuordnungen löschen</button>'
        : '<p class="small">Noch keine Zuordnungen gespeichert.</p>'
    }
    draw()
    list.onclick = (event) => {
      const trigger = event.target.closest('button')
      if (!trigger || save.disabled) return
      const all = trigger.id === 'hhForgetAll'
      const query = all ? null : entries[Number(trigger.dataset.forget)].query
      status.textContent = ''
      const prompt = document.createElement('div')
      prompt.className = 'hh-confirm inset'
      prompt.innerHTML = `<strong>${all ? 'Alle Zuordnungen endgültig löschen?' : 'Zuordnung für «' + e(query) + '» löschen?'}</strong>
        <div class="row"><button type="button" class="btn grow" id="hhCancel">Abbrechen</button>
        <button type="button" class="btn grow danger" id="hhConfirm">Löschen</button></div>`
      list.after(prompt)
      list.hidden = true
      const cancel = prompt.querySelector('#hhCancel')
      const confirm = prompt.querySelector('#hhConfirm')
      function finish(focus) {
        prompt.remove()
        list.hidden = false
        focus.focus()
      }
      cancel.onclick = () => finish(trigger)
      cancel.focus()
      confirm.onclick = async () => {
        confirm.disabled = cancel.disabled = save.disabled = true
        try {
          await api('household/forget', 'POST', { query })
          entries = all ? [] : entries.filter((entry) => entry.query !== query)
          draw()
          finish(summary)
          status.textContent = all ? 'Alle Zuordnungen gelöscht.' : 'Zuordnung gelöscht.'
          await reload()
        } catch (err) {
          if (form.isConnected && modal.open) toast(err.message)
        } finally {
          confirm.disabled = cancel.disabled = save.disabled = false
        }
      }
    }
  }

  async function open() {
    const previous = modal.open && modal.firstElementChild
    const { profile, provider, memory } = await api('household')
    if (previous && (!modal.open || modal.firstElementChild !== previous)) return
    show(
      'Produktsuche & Haushalt',
      `<form id="household" autocomplete="off">
      ${providerFields(profile, provider)}
      ${preferencesFields(profile)}
      <section class="hh-learning">
        ${toggle('hhLearn', 'learn', 'Aus Belegen lernen', 'receipt-text', profile.learn)}
        <p id="hhLearnHint" class="small">Rappen berücksichtigt bestätigte Kassenbons der letzten 90 Tage lokal, auch ohne KI.</p>
        <details id="hhMemory"><summary></summary>
          <p class="small">Hier verwaltest du von Hand gemerkte Produkte. Deine Kassenbons bleiben erhalten.</p>
          <div class="hh-list"></div>
        </details>
        <p class="small" id="hhStatus" role="status"></p>
      </section>
      <footer><button type="submit" class="btn full primary" id="hhSave">${ic('check')}Speichern</button></footer>
    </form>`,
    )
    const form = $('#household')
    const fields = form.elements
    const test = form.querySelector('#hhTest')
    if (test) {
      const result = form.querySelector('#hhResult')
      fields.model.onchange = () => { result.textContent = '' }
      test.onclick = async () => {
        test.disabled = fields.model.disabled = true
        result.textContent = 'Modell wird geprüft …'
        try {
          const checked = await api('household/test-model', 'POST', { model: fields.model.value, confirm: true })
          result.textContent = checked.model + ' hat den Test erfolgreich beantwortet.'
          if (D.smart.enabled && checked.model === D.smart.model) smartKey = ''
        } catch (err) {
          result.textContent = err.message
        } finally {
          test.disabled = fields.model.disabled = false
        }
      }
    }
    $('#modal .modal-head .square').focus({ preventScroll: true })
    bindMemory(form, memory)
    submitOnce(form, async () => {
      const update = {
        enabled: provider.configured && fields.enabled.checked,
        model: provider.configured ? fields.model.value : profile.model,
        learn: fields.learn.checked,
        max_premium: fields.max_premium.valueAsNumber,
        brands: values(form, 'brands'),
        avoid: values(form, 'avoid'),
      }
      for (const [name] of preferences) update[name] = fields[name].checked
      form.inert = true
      try {
        await api('household', 'PUT', update)
      } finally {
        form.inert = false
      }
      if (modal.open && form.isConnected) modal.close()
      await reload().catch((err) => {
        throw Error('Gespeichert. ' + err.message)
      })
      toast('Haushaltsprofil gespeichert.')
    })
  }
  return { open }
})()
