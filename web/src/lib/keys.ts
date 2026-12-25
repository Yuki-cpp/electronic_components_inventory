/** Keyboard shortcuts of a single key. */

export const SEARCH_ID = 'search-parts'
const LAYERS = '[role=dialog], [role=alertdialog], [role=menu], [role=listbox]'
const OWN_KEYS = 'input:not([type=checkbox]), textarea, select, canvas, [contenteditable], [role=radio], [role=tab], [role=slider]'

/** Whether a key is meant as a shortcut: not typed into a field, and not for a dialog or menu that is open.
 *
 * `layers` is how many of those the page itself has open.
 */
export function isPlainKey(event: KeyboardEvent, layers = 0) {
  if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) return false
  if (event.target instanceof Element && event.target.closest(OWN_KEYS)) return false
  return document.querySelectorAll(LAYERS).length === layers
}
