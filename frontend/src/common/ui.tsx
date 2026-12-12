import type { ButtonHTMLAttributes, ReactNode } from 'react'
import { STATUS_LABEL } from './format'

const TONE: Record<string, string> = {
  LIVE: 'ok', READY: 'ok', OLLAMA: 'ok',
  FAILED: 'err',
  PARTIAL: 'warn', MIXED: 'warn', EMPTY: 'warn', TEMPLATE_FALLBACK: 'warn',
  RUNNING: 'info', RENDERING: 'info',
}

/** Status pill: tone comes from `tone`, or from the API `status`; text from `children` or the status label. */
export function Badge({ status, tone, children }: { status?: string; tone?: string; children?: ReactNode }) {
  const t = tone ?? (status ? TONE[status] : undefined) ?? 'muted'
  return <span className={`badge badge-${t}`}>{children ?? (status ? (STATUS_LABEL[status] ?? status) : null)}</span>
}

export const MockTag = () => (
  <span className="badge badge-mock" title="Generated in mock mode, not from the real API">
    Mock
  </span>
)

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

/** Warning badges with optional trailing note; renders nothing without warnings. */
export function Warnings({ items, children }: { items: string[]; children?: ReactNode }) {
  return items.length ? (
    <p className="cr-warn">
      {items.map((w) => (
        <Badge key={w} tone="warn">
          {w}
        </Badge>
      ))}
      {children}
    </p>
  ) : null
}
