/** Where a chat input row was on screen: the row and its square send button. */
export interface RowPlace {
  row: DOMRect
  send: DOMRect | null
}

/** The input row and its square send button on screen now. */
export function rowPlace(row: Element): RowPlace {
  return { row: row.getBoundingClientRect(), send: row.querySelector('.btn-primary')?.getBoundingClientRect() ?? null }
}

/**
 * Move an input row from where the previous one was to its own place, changing its size smoothly: the row's width, its
 * field's height (the row follows it) and the send button's size, then its position. `framed` marks the start field, whose
 * frame glow and paperclip fade in. Returns the running animations; the caller cancels them.
 */
export function morphRow(row: HTMLElement, from: RowPlace, framed: boolean, o: KeyframeAnimationOptions): Animation[] {
  // Screen px per layout px of the row (camera zoom × block scale); its width is content-box, so padding and border come off.
  const k = row.getBoundingClientRect().width / row.offsetWidth
  const width = getComputedStyle(row).width
  const extra = row.offsetWidth - parseFloat(width)
  const anims = [row.animate([{ width: `${from.row.width / k - extra}px` }, { width }], o)]
  // The row's height follows its field: the field grows or shrinks so the row starts at the previous row's height.
  // The button is never taller than that field, or it would stretch the row.
  const field = row.querySelector<HTMLElement>('input:not([type=file])')
  const fieldFrom = field ? from.row.height / k - (row.offsetHeight - field.offsetHeight) : Infinity
  if (field) anims.push(field.animate([{ height: `${fieldFrom}px` }, { height: getComputedStyle(field).height }], o))
  const send = row.querySelector<HTMLElement>('.btn-primary')
  if (send && from.send) {
    const { width: w, height: h } = getComputedStyle(send)
    const side = Math.min(from.send.height / k, fieldFrom)
    anims.push(send.animate([{ width: `${side}px`, height: `${side}px` }, { width: w, height: h }], o))
  }
  // The paperclip, like the button, never stretches the row; on the start field it fades in with the frame glow.
  const clip = row.querySelector<HTMLElement>('.btn-ghost')
  if (clip) {
    const h = getComputedStyle(clip).height
    const fade = framed ? [{ opacity: 0 }, { opacity: 1 }] : [{}, {}]
    anims.push(clip.animate([{ ...fade[0], height: `${Math.min(fieldFrom, parseFloat(h))}px` }, { ...fade[1], height: h }], o))
  }
  if (framed) anims.push(row.animate([{ boxShadow: 'none' }, { boxShadow: getComputedStyle(row).boxShadow }], o))
  // Measured with those start sizes applied: a row anchored at its bottom or centred moves when its height or width changes.
  const to = row.getBoundingClientRect()
  anims.push(row.animate([{ transform: `translate(${(from.row.left - to.left) / k}px,${(from.row.top - to.top) / k}px)` }, { transform: 'none' }], o))
  return anims
}
