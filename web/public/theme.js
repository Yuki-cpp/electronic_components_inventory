// Runs before the page is drawn, so that a dark page does not flash white, nor another look the classic one.
;(() => {
  let theme = 'system'
  let look = 'classic'
  try {
    theme = localStorage.getItem('theme') || theme
    look = localStorage.getItem('look') || look
  } catch {}
  const isDark = theme === 'dark' || (theme === 'system' && matchMedia('(prefers-color-scheme: dark)').matches)
  document.documentElement.classList.toggle('dark', isDark)
  if (/^[a-z]+$/.test(look) && look !== 'classic') document.documentElement.dataset.look = look
})()
