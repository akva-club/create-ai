import { useEffect, useId, useLayoutEffect, useRef, useState, type ComponentPropsWithRef, type CSSProperties, type KeyboardEvent, type ReactNode, type Ref } from 'react'
import { Check, ChevronDown, CircleAlert, Info, Loader2, TriangleAlert, type LucideIcon } from 'lucide-react'
import { STATUS_LABEL } from './format'
import type { Notice } from './notices'

const TONE: Record<string, string> = {
  LIVE: 'ok', READY: 'ok', OLLAMA: 'ok', GENERATED: 'ok',
  FAILED: 'err',
  PARTIAL: 'warn', MIXED: 'warn', EMPTY: 'warn', TEMPLATE_FALLBACK: 'warn',
  RENDERING: 'info', QUEUED: 'info',
}

/** Status pill: tone comes from `tone`, or from the API `status`; text from `children` or the status label. A running status shows a spinner. */
export function Badge({ status, tone, children }: { status?: string; tone?: string; children?: ReactNode }) {
  const t = tone ?? (status ? TONE[status] : undefined) ?? 'muted'
  const loading = !children && status === 'RUNNING'
  return (
    <span className={`badge badge-${t}`} role={loading ? 'status' : undefined}>
      {loading && <Loader2 size={11} className="cr-spin" aria-hidden />}
      {children ?? (status ? (STATUS_LABEL[status] ?? status) : null)}
    </span>
  )
}

/** Placeholder for a section or list with nothing to show yet. */
export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="empty">
      <strong>{title}</strong>
      {children && <p>{children}</p>}
    </div>
  )
}

type ButtonProps = ComponentPropsWithRef<'button'> & {
  variant?: 'primary' | 'ghost'
  icon?: ReactNode
  /** Text shown instead of `children` while the action runs; the button is disabled meanwhile. */
  busy?: ReactNode | false
}

/** Section action button. Defaults to `type="button"` so it never submits a form by accident. While busy, a spinner takes the icon's place. */
export function Button({ variant = 'ghost', icon, busy, className, disabled, children, type = 'button', ...rest }: ButtonProps) {
  const lead = busy ? <Loader2 size={14} className="cr-spin" aria-hidden /> : icon
  return (
    <button type={type} className={`btn-${variant} cr-btn${className ? ` ${className}` : ''}`} aria-busy={!!busy} disabled={disabled || !!busy} {...rest}>
      {lead}
      {lead && ' '}
      {busy || children}
    </button>
  )
}

interface ChoiceChipProps {
  group: string
  value: string | number
  selected: boolean
  children: ReactNode
  choose(): void
}

/** Keep native single selection and arrow-key navigation inside each group of tags. */
export function ChoiceChip({ group, value, selected, children, choose }: ChoiceChipProps): ReactNode {
  return <label className="choice-chip">
    <input type="radio" name={group} value={value} checked={selected} onChange={choose} />
    {children}
    {selected && <Check className="choice-tick" size={14} strokeWidth={3} aria-hidden />}
  </label>
}

interface ToolButtonsProps<T extends string> {
  label: string
  tools: readonly { id: T; label: string; Icon: LucideIcon; disabled?: boolean }[]
  active: NoInfer<T>
  onSelect(id: NoInfer<T>): void
  buttonRefs?: Partial<Record<T, Ref<HTMLButtonElement>>>
}

/** Show every tool and keep the current view intact when its button is pressed again. */
export function ToolButtons<T extends string>({ label, tools, active, onSelect, buttonRefs }: ToolButtonsProps<T>): ReactNode {
  return <div className="tool-buttons" role="group" aria-label={label}>
    {tools.map(({ id, label, Icon, disabled }) =>
      <Button key={id} ref={buttonRefs?.[id]} variant={active === id ? 'primary' : 'ghost'}
        aria-pressed={active === id} disabled={disabled} icon={<Icon size={18} aria-hidden />}
        onClick={active === id ? undefined : () => onSelect(id)}>
        <span>{label}</span>
      </Button>)}
  </div>
}

/** Text-line skeletons for content still loading from the server; the label is read to screen readers. */
export function Loading({ label, lines = 3 }: { label: string; lines?: number }): ReactNode {
  return (
    <div className="skeleton-stack" role="status" aria-label={label}>
      {Array.from({ length: lines }, (_, i) => (
        <span key={i} className="skeleton" style={{ width: i === lines - 1 ? '60%' : '100%' }} />
      ))}
    </div>
  )
}

/** Error message announced to screen readers; renders nothing without text. */
export function ErrorText({ children }: { children?: ReactNode }) {
  return children ? (
    <p className="err" role="alert">
      {children}
    </p>
  ) : null
}

/** Page block with a visible heading that also names the landmark. */
export function Section({ title, className = 'cr', children }: { title: string; className?: string; children: ReactNode }) {
  return (
    <section className={className} aria-label={title}>
      <h2 className="dr-h">{title}</h2>
      {children}
    </section>
  )
}

/** Labelled form control: pass one input, select or textarea as the child. */
export function Field({ label, narrow, children }: { label: ReactNode; narrow?: boolean; children: ReactNode }) {
  return (
    <label className={narrow ? 'vd-field vd-narrow' : 'vd-field'}>
      <span>{label}</span>
      {children}
    </label>
  )
}

export type SelectOption = { value: string; label: ReactNode }

type SelectProps = {
  value: string
  options: SelectOption[]
  onChange: (value: string) => void
  /** Shown when no option matches `value`. */
  placeholder?: ReactNode
  disabled?: boolean
  'aria-label'?: string
  className?: string
}

/** Dropdown in the house style: a button that opens a listbox. Keyboard: arrows, Home/End, Enter/Space to pick, Escape to close. */
export function Select({ value, options, onChange, placeholder, disabled, className, 'aria-label': ariaLabel }: SelectProps) {
  const id = useId()
  const root = useRef<HTMLDivElement>(null)
  const [open, setOpen] = useState(false)
  const selected = options.findIndex((o) => o.value === value)
  const [active, setActive] = useState(selected)

  useEffect(() => {
    if (!open) return
    const close = (e: PointerEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('pointerdown', close)
    return () => document.removeEventListener('pointerdown', close)
  }, [open])

  useEffect(() => {
    if (open) root.current?.querySelector(`#${CSS.escape(`${id}-${active}`)}`)?.scrollIntoView({ block: 'nearest' })
  }, [open, active, id])

  const show = () => {
    setActive(Math.max(selected, 0))
    setOpen(true)
  }
  const pick = (i: number) => {
    setOpen(false)
    if (options[i] && options[i].value !== value) onChange(options[i].value)
  }
  const onKeyDown = (e: KeyboardEvent<HTMLButtonElement>) => {
    const last = options.length - 1
    const move: Record<string, number> = { ArrowDown: active + 1, ArrowUp: active - 1, Home: 0, End: last }
    if (e.key in move) {
      e.preventDefault()
      if (!open) show()
      else setActive(Math.min(Math.max(move[e.key], 0), last))
    } else if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault()
      if (open) pick(active)
      else show()
    } else if (e.key === 'Escape' && open) {
      e.preventDefault()
      e.stopPropagation()
      setOpen(false)
    } else if (e.key === 'Tab') setOpen(false)
  }

  return (
    <div ref={root} className={`select${open ? ' select-open' : ''}${className ? ` ${className}` : ''}`}>
      <button
        type="button"
        className="select-btn"
        role="combobox"
        aria-label={ariaLabel}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={`${id}-list`}
        aria-activedescendant={open ? `${id}-${active}` : undefined}
        disabled={disabled}
        onClick={() => (open ? setOpen(false) : show())}
        onKeyDown={onKeyDown}
      >
        <span className={selected < 0 ? 'select-value muted' : 'select-value'}>{selected < 0 ? placeholder : options[selected].label}</span>
        <ChevronDown size={15} aria-hidden className="select-chevron" />
      </button>
      {/* Always mounted so CSS can fade it out on close, not only in on open. */}
      <ul id={`${id}-list`} role="listbox" className="select-list" aria-label={ariaLabel} hidden={!open}>
        {options.map((o, i) => (
          <li
            key={o.value}
            id={`${id}-${i}`}
            role="option"
            aria-selected={i === selected}
            className={i === active ? 'select-opt select-active' : 'select-opt'}
            onPointerEnter={() => setActive(i)}
            onPointerDown={(e) => e.preventDefault()}
            onClick={() => pick(i)}
          >
            <span>{o.label}</span>
            {i === selected && <Check size={13} aria-hidden />}
          </li>
        ))}
      </ul>
    </div>
  )
}

/** Row of label/value metrics. */
export function Stats({ items, className = 'cr-stats', label }: { items: [ReactNode, ReactNode][]; className?: string; label?: string }) {
  return (
    <dl className={className} aria-label={label}>
      {items.map(([dt, dd], i) => (
        <div key={i}>
          <dt>{dt}</dt>
          <dd>{dd}</dd>
        </div>
      ))}
    </dl>
  )
}

const NOTICE_ICON = { warn: TriangleAlert, info: Info, err: CircleAlert }

/** Readable warnings: icon, short title and one-line explanation; renders nothing without items. Compact notices are one line each, with the explanation on hover and for screen readers. */
export function Notices({ items, compact = false, children }: { items: Notice[]; compact?: boolean; children?: ReactNode }) {
  return items.length || children ? (
    <ul className={compact ? 'notices notices-compact' : 'notices'}>
      {items.map((n) => {
        const Icon = NOTICE_ICON[n.tone]
        return (
          <li key={n.code} className={`notice notice-${n.tone}`} title={compact && n.detail ? n.detail : undefined}>
            <Icon size={compact ? 13 : 15} aria-hidden />
            <div>
              <b>{n.title}</b>
              {n.detail && <span className={compact ? 'sr-only' : undefined}>{n.detail}</span>}
            </div>
          </li>
        )
      })}
      {children && <li className="notice-note">{children}</li>}
    </ul>
  ) : null
}

const THINKING_STEP_MS = 2400
/** How long a new pending step takes to grow into place. */
const THINKING_GROW_MS = 360

/** How long an element kept by `useExit` plays its CSS exit (`[data-leaving]` in primitives.css). */
const EXIT_MS = 160

/**
 * Keeps the last non-null `value` for a short exit after `value` turns null, so its element can fade out
 * instead of vanishing. Mark the element with `data-leaving` while `leaving` is true; `shown` is null once it is gone.
 */
export function useExit<T>(value: T | null): { shown: T | null; leaving: boolean } {
  const [kept, setKept] = useState<T | null>(value)
  // Adjusting state while rendering: the new value shows in this same render, with no extra frame.
  if (value !== null && value !== kept) setKept(value)
  useEffect(() => {
    if (value !== null) return
    const timer = setTimeout(() => setKept(null), EXIT_MS)
    return () => clearTimeout(timer)
  }, [value])
  return { shown: value ?? kept, leaving: value === null && kept !== null }
}

/**
 * Pending-reply status of a chat: walks through `steps` one at a time and holds on the last one
 * until the parent unmounts it. Finished steps stay listed with a check; the current one shimmers.
 * `leaving` plays its exit (see `useExit`).
 */
export function Thinking({ steps, label, leaving = false }: { steps: string[]; label: string; leaving?: boolean }): ReactNode {
  const [at, setAt] = useState(0)
  const list = useRef<HTMLOListElement>(null)
  useEffect(() => {
    if (at >= steps.length - 1) return
    const timer = setTimeout(() => setAt(at + 1), THINKING_STEP_MS)
    return () => clearTimeout(timer)
  }, [at, steps.length])
  // A new step grows into place, so whatever sits above the status moves up smoothly instead of jumping.
  useLayoutEffect(() => {
    const step = list.current?.lastElementChild
    if (!at || !list.current || !(step instanceof HTMLElement) || matchMedia('(prefers-reduced-motion: reduce)').matches) return
    const gap = parseFloat(getComputedStyle(list.current).rowGap) || 0
    step.animate([{ height: '0px', marginTop: `${-gap}px` }, { height: `${step.offsetHeight}px`, marginTop: '0px' }],
      { duration: THINKING_GROW_MS, easing: 'cubic-bezier(0.2, 0.8, 0.2, 1)' })
  }, [at])
  return (
    <div className="thinking" role="status" aria-label={label} data-leaving={leaving || undefined}>
      <ol className="thinking-steps" aria-hidden ref={list}>
        {steps.slice(0, at).map((step) => (
          <li key={step} className="thinking-done"><Check size={12} />{step}</li>
        ))}
        <li key={steps[at]} className="thinking-now"><span className="thinking-orb" />{steps[at]}</li>
      </ol>
      <span className="thinking-bar" aria-hidden style={{ '--p': (at + 1) / steps.length } as CSSProperties} />
    </div>
  )
}
