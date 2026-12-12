import { useEffect, useState, type ButtonHTMLAttributes, type CSSProperties, type ReactNode } from 'react'
import { Check, CircleAlert, Info, Loader2, TriangleAlert } from 'lucide-react'
import { STATUS_LABEL } from './format'
import type { Notice } from './notices'

const TONE: Record<string, string> = {
  LIVE: 'ok', READY: 'ok', OLLAMA: 'ok',
  FAILED: 'err',
  PARTIAL: 'warn', MIXED: 'warn', EMPTY: 'warn', TEMPLATE_FALLBACK: 'warn',
  RENDERING: 'info',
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

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: 'primary' | 'ghost'
  icon?: ReactNode
  /** Text shown instead of `children` while the action runs; the button is disabled meanwhile. */
  busy?: ReactNode | false
}

/** Section action button. Defaults to `type="button"` so it never submits a form by accident. */
export function Button({ variant = 'ghost', icon, busy, className, disabled, children, type = 'button', ...rest }: ButtonProps) {
  return (
    <button type={type} className={`btn-${variant} cr-btn${className ? ` ${className}` : ''}`} disabled={disabled || !!busy} {...rest}>
      {icon}
      {icon && ' '}
      {busy || children}
    </button>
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

/**
 * Pending-reply status of a chat: walks through `steps` one at a time and holds on the last one
 * until the parent unmounts it. Finished steps stay listed with a check; the current one shimmers.
 */
export function Thinking({ steps, label }: { steps: string[]; label: string }): ReactNode {
  const [at, setAt] = useState(0)
  useEffect(() => {
    if (at >= steps.length - 1) return
    const timer = setTimeout(() => setAt(at + 1), THINKING_STEP_MS)
    return () => clearTimeout(timer)
  }, [at, steps.length])
  return (
    <div className="thinking" role="status" aria-label={label}>
      <ol className="thinking-steps" aria-hidden>
        {steps.slice(0, at).map((step) => (
          <li key={step} className="thinking-done"><Check size={12} />{step}</li>
        ))}
        <li key={steps[at]} className="thinking-now"><span className="thinking-orb" />{steps[at]}</li>
      </ol>
      <span className="thinking-bar" aria-hidden style={{ '--p': (at + 1) / steps.length } as CSSProperties} />
    </div>
  )
}
