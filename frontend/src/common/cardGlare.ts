// Cards on an open section page; inside a board card the page is inert, so the pointer never reaches them there.
const CARD = '.page .cr-card'

/**
 * Installs one delegated pointer listener that moves the glare of the hovered section page card to the cursor
 * (styles in creators/creators.css, shown only on :hover).
 * Side effects: writes --mx and --my on the hovered card. Returns the function that removes the listener.
 */
export function installCardGlare(): () => void {
  const move = (e: PointerEvent): void => {
    if (e.pointerType !== 'mouse' || !(e.target instanceof Element)) return
    const card = e.target.closest<HTMLElement>(CARD)
    if (!card) return
    const r = card.getBoundingClientRect()
    card.style.setProperty('--mx', `${((e.clientX - r.left) / r.width) * 100}%`)
    card.style.setProperty('--my', `${((e.clientY - r.top) / r.height) * 100}%`)
  }
  document.addEventListener('pointermove', move, { passive: true })
  return () => document.removeEventListener('pointermove', move)
}
