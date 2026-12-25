// Runs before the page is drawn, so that a dark page does not flash white.
;(() => {
  let theme = 'system'
  try {
    theme = localStorage.getItem('theme') || theme
  } catch {}
  const isDark = theme === 'dark' || (theme === 'system' && matchMedia('(prefers-color-scheme: dark)').matches)
  document.documentElement.classList.toggle('dark', isDark)
})()
