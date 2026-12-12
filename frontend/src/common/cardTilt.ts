// Cards on an open section page; inside a board card the page is inert, so the pointer never reaches them there.
const CARD = '.page .cr-card'
// Largest tilt toward the cursor, in degrees; small so text on wide cards stays readable.
const MAX_DEG = 4

/**
 * Installs one delegated pointer listener that tilts the hovered section page card toward the cursor
 * and moves its glare (styles in creators/creators.css, applied only on :hover).
 * Side effects: writes --tx, --ty, --mx and --my on the hovered card. Returns the function that removes the listener.
 */
export function installCardTilt(): () => void {
  const move = (e: PointerEvent): void => {
    if (e.pointerType !== 'mouse' || !(e.target instanceof Element)) return
    const card = e.target.closest<HTMLElement>(CARD)
    if (!card) return
    const r = card.getBoundingClientRect()
    const fx = (e.clientX - r.left) / r.width
    const fy = (e.clientY - r.top) / r.height
    card.style.setProperty('--tx', `${(fx - 0.5) * 2 * MAX_DEG}deg`)
    card.style.setProperty('--ty', `${-(fy - 0.5) * 2 * MAX_DEG}deg`)
    card.style.setProperty('--mx', `${fx * 100}%`)
    card.style.setProperty('--my', `${fy * 100}%`)
  }
  document.addEventListener('pointermove', move, { passive: true })
  return () => document.removeEventListener('pointermove', move)
}
