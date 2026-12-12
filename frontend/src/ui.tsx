import type { ReactNode } from 'react'
import { STATUS_LABEL } from './lib/format'

const TONE: Record<string, string> = {
  LIVE: 'ok', READY: 'ok', OLLAMA: 'ok',
  FAILED: 'err',
  PARTIAL: 'warn', MIXED: 'warn', EMPTY: 'warn', TEMPLATE_FALLBACK: 'warn',
  RUNNING: 'info', RENDERING: 'info',
}

export function Badge({ status, tone, children }: { status?: string; tone?: string; children?: ReactNode }) {
  const t = tone ?? (status ? TONE[status] : undefined) ?? 'muted'
  return <span className={`badge badge-${t}`}>{children ?? (status ? (STATUS_LABEL[status] ?? status) : null)}</span>
}

export const MockTag = () => (
  <span className="badge badge-mock" title="Generated in mock mode, not from the real API">
    Mock
  </span>
)

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="empty">
      <strong>{title}</strong>
      {children && <p>{children}</p>}
    </div>
  )
}
