import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'

// Delay between one line's fade and the next.
const LINE_MS = 80
// Last text shown per slot: a release switch remounts Board (App.tsx), and only a text that differs from the old card's fades in.
const shown = new Map<string, string>()

/** Split a laid-out text node into its wrapped lines, at the word where each new line starts. */
function wrappedLines(node: Text): string[] {
  const text = node.data
  const range = document.createRange()
  const lines: string[] = []
  let from = 0
  let top: number | null = null
  for (const word of text.matchAll(/\S+/g)) {
    range.setStart(node, word.index)
    range.setEnd(node, word.index + 1)
    const y = range.getBoundingClientRect().top
    if (top !== null && y > top + 1) {
      lines.push(text.slice(from, word.index))
      from = word.index
    }
    top = y
  }
  lines.push(text.slice(from))
  return lines
}

/**
 * Text that fades in line by line whenever it changes, including against the slot's text before a remount.
 * `order` delays the first line by that many line steps, so a title and the text under it fade in as one sequence.
 */
export function FadeText({ slot, text, order = 0 }: { slot: string; text: string; order?: number }): ReactNode {
  const [run, setRun] = useState<{ text: string; fade: boolean; lines: string[] | null }>(() => ({ text, fade: (shown.get(slot) ?? text) !== text, lines: null }))
  // A new text starts a new fade (React's update-during-render pattern).
  if (run.text !== text) setRun({ text, fade: true, lines: null })
  const measure = useRef<HTMLSpanElement>(null)
  // The text is laid out once, hidden, to find its line breaks; the lines replace it before the first paint.
  useLayoutEffect(() => {
    const node = measure.current?.firstChild
    if (!run.fade || run.lines || !(node instanceof Text)) return
    const lines = wrappedLines(node)
    setRun((r) => (r.text === run.text ? { ...r, lines } : r))
  }, [run])
  useEffect(() => {
    shown.set(slot, text)
  }, [slot, text])
  if (!run.fade) return text
  if (!run.lines) return <span ref={measure} className="text-wait">{text}</span>
  // Keyed by the text, so each change mounts new lines and their fades play again.
  return (
    <span key={text}>
      {run.lines.map((line, i) => <span key={i} className="text-fade" style={{ animationDelay: `${(order + i) * LINE_MS}ms` }}>{line}</span>)}
    </span>
  )
}
