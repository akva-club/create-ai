import { useState, type ReactNode } from 'react'
import { Check, Copy, Sparkles } from 'lucide-react'
import type { MarketingAction, MarketingWorkspace, Project } from '../api/types'
import { Button, ErrorText } from '../common/ui'

export interface WorkspaceProps {
  project: Project
  data: MarketingWorkspace
  busy: MarketingAction['action'] | null
  refresh(): void
  save(action: MarketingAction): Promise<boolean>
}

/** Copy only when requested, preserving visible text when permission is denied. */
export function CopyText({ text }: { text: string }): ReactNode {
  const [copied, setCopied] = useState('')
  const [failed, setFailed] = useState(false)
  const done = !!text && copied === text
  return <div className="cr-run">
    <Button disabled={!text} icon={done ? <Check size={14} /> : <Copy size={14} />} onClick={async () => {
      try {
        await navigator.clipboard.writeText(text)
        setCopied(text)
        setFailed(false)
      } catch {
        setFailed(true)
      }
    }}>{done ? 'Copied' : 'Copy'}</Button>
    <ErrorText>{failed && 'Select the text and copy it manually.'}</ErrorText>
  </div>
}

/** Explain the single optional model call shared by all sections. */
export function Generate({ busy, save }: Pick<WorkspaceProps, 'busy' | 'save'>): ReactNode {
  return <div className="mk-create">
    <div><strong>Build a marketing plan</strong>
      <p className="cr-small">One AI request for strategy, two audience tests and a promotion kit. Saved for this brief.</p></div>
    <Button variant="primary" icon={<Sparkles size={15} />} busy={busy === 'generate' && 'Writing plan…'}
      disabled={!!busy} onClick={() => save({ action: 'generate' })}>Generate plan</Button>
  </div>
}
