/* Applies the saved look (style A/B, light/dark/system) before the page paints, so there is no flash of the wrong theme.
   Kept as a separate file because the Content-Security-Policy only allows scripts from the same origin. */
(function () {
  try {
    var c = JSON.parse(localStorage.getItem('hackeduler-theme') || '{}')
    var d = JSON.parse(localStorage.getItem('hackeduler-theme-defaults') || '{}')
    var style = (c.style === 'A' || c.style === 'B') ? c.style : (d.style === 'B' ? 'B' : 'A')
    var mode = (c.mode === 'light' || c.mode === 'dark' || c.mode === 'system') ? c.mode : (d.mode === 'light' || d.mode === 'dark' ? d.mode : 'system')
    var dark = mode === 'dark' || (mode === 'system' && window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches)
    var r = document.documentElement
    r.setAttribute('data-style', style.toLowerCase())
    r.setAttribute('data-mode', dark ? 'dark' : 'light')
  } catch (e) { /* storage blocked: the app sets the look itself once it loads */ }
})()
