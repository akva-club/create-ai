import type { TextItem } from './clip'

// Shared with the preview CSS (.ve-text): weight, line height, wrap width, box padding and colour.
export const TEXT_WEIGHT = 700
export const LINE_HEIGHT = 1.2
export const WRAP = 0.9
export const BOX_PAD = 0.3
export const BOX_COLOR = 'rgb(0 0 0 / 0.6)'

/** Break `text` into lines no wider than `maxWidth` with the context's current font, keeping its own line breaks. */
export function wrapLines(g: CanvasRenderingContext2D, text: string, maxWidth: number): string[] {
  const lines: string[] = []
  for (const paragraph of text.split('\n')) {
    let line = ''
    for (const word of paragraph.split(/\s+/).filter(Boolean)) {
      const next = line ? `${line} ${word}` : word
      if (line && g.measureText(next).width > maxWidth) {
        lines.push(line)
        line = word
      } else line = next
    }
    lines.push(line)
  }
  return lines
}

/** Draw `texts` centred on their positions in a `width` × `height` frame, in the `font` family the preview uses. */
export function drawTexts(g: CanvasRenderingContext2D, texts: TextItem[], width: number, height: number, font: string): void {
  g.save()
  g.textAlign = 'center'
  g.textBaseline = 'middle'
  for (const t of texts) {
    const px = t.size * height
    const lh = px * LINE_HEIGHT
    g.font = `${TEXT_WEIGHT} ${px}px ${font}`
    const lines = wrapLines(g, t.text, width * WRAP)
    const cx = t.x * width
    let top = t.y * height - (lines.length * lh) / 2
    for (const line of lines) {
      if (t.box && line) {
        const w = g.measureText(line).width + 2 * BOX_PAD * px
        g.shadowColor = 'transparent'
        g.fillStyle = BOX_COLOR
        g.beginPath()
        g.roundRect(cx - w / 2, top, w, lh, px * 0.2)
        g.fill()
      } else {
        g.shadowColor = 'rgb(0 0 0 / 0.6)'
        g.shadowBlur = px * 0.12
      }
      g.fillStyle = t.color
      g.fillText(line, cx, top + lh / 2)
      top += lh
    }
  }
  g.restore()
}
