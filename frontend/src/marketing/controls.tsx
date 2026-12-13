import { useState, type ReactNode } from 'react'
import { ArrowUpRight, Check, Copy, Sparkles } from 'lucide-react'
import type { MarketingAction, MarketingWorkspace, Project } from '../api/types'
import { Button, ErrorText } from '../common/ui'

export type WorkspaceAction = Exclude<MarketingAction, { action: 'result' }>

export interface WorkspaceProps {
  project: Project
  data: MarketingWorkspace
  busy: WorkspaceAction['action'] | null
  save(action: WorkspaceAction): Promise<boolean>
}

export interface EvidenceNavigation {
  navigate(section: 'video' | 'creators'): void
}

/** Open research tools on this release without starting a paid search. */
export function ResearchLinks({ navigate }: EvidenceNavigation): ReactNode {
  return <>
    <Button onClick={() => navigate('video')}>Open Video <ArrowUpRight size={14} /></Button>
    <Button onClick={() => navigate('creators')}>Open Creators <ArrowUpRight size={14} /></Button>
  </>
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
export function Generate({ busy, save, data }: Pick<WorkspaceProps, 'busy' | 'save' | 'data'>): ReactNode {
  const update = data.plan?.canUpdateFromTrends
  return <div className="mk-create">
    <span>{update ? 'New TikTok examples are ready.' : 'Get a posting strategy and captions.'}</span>
    <Button variant="primary" icon={<Sparkles size={15} />} busy={busy === 'generate' && 'Writing plan…'}
      disabled={!!busy} onClick={() => save({ action: 'generate' })}>{update ? 'Update plan with trends' : 'Create promotion plan'}</Button>
  </div>
}
