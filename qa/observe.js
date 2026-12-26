window.signals = { taps: 0, long: [], errors: [], swipes: 0, timings: [], pointerTypes: {} }
document.addEventListener('touchstart', () => signals.taps++, { capture: true, passive: true })
document.addEventListener(
  'pointerdown',
  (e) => {
    signals.pointerTypes[e.pointerType] = (signals.pointerTypes[e.pointerType] || 0) + 1
  },
  true,
)
document.addEventListener('touchmove', () => signals.swipes++, { capture: true, passive: true })
document.addEventListener(
  'click',
  (ev) => {
    const button = ev.target.closest('[data-do]')
    if (!button) return
    const [action, id] = button.dataset.do.split(':')
    if (!['tick', 'limit'].includes(action)) return
    const begin = ev.timeStamp,
      state = button.getAttribute('aria-checked')
    function check() {
      const n = document.querySelector('[data-do="' + action + ':' + id + '"]')
      if (
        n &&
        (action === 'tick'
          ? n.getAttribute('aria-checked') !== state
          : n.getAttribute('aria-pressed') === 'true')
      ) {
        requestAnimationFrame(() =>
          signals.timings.push({ action, id, ms: Math.round(performance.now() - begin) }),
        )
      } else if (performance.now() - begin < 4500) requestAnimationFrame(check)
    }
    requestAnimationFrame(check)
  },
  true,
)
new PerformanceObserver((l) => {
  signals.long.push(...l.getEntries().map((e) => Math.round(e.duration)))
}).observe({ type: 'longtask', buffered: true })
window.addEventListener('unhandledrejection', (e) => signals.errors.push(e.reason?.message))
