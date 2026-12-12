import { useState, type ReactNode } from 'react'
import type { PlanItem, PlanOptions, PostEditInput, PostStatus, VideoScript } from '../api/types'
import { Button, Field } from '../common/ui'
import { planDate } from './planning'

interface Props {
  item: PlanItem
  script: VideoScript
  options: PlanOptions
  busy: boolean
  save(edit: PostEditInput): void
  cancel(): void
}

/** Keep an unsaved post local until the server accepts the exact revision. */
export function PostEditor({ item, script, options, busy, save, cancel }: Props): ReactNode {
  const [edit, setEdit] = useState<PostEditInput>({
    date: item.date, task: item.task, hook: script.hook, alternateHook: script.alternateHook!,
    shots: script.shots, caption: script.caption, cta: script.cta!, hypothesis: script.hypothesis!,
    status: item.status!, locked: item.locked!, videoUrl: item.videoUrl,
  })
  const fixed = !!item.locked || item.status === 'Published'

  /** Bind a required prose field to the editable copy. */
  function text(key: 'task' | 'hook' | 'alternateHook' | 'caption' | 'cta' | 'hypothesis', label: string): ReactNode {
    return <Field label={label}>
      <textarea required rows={2} maxLength={280} value={edit[key]} onChange={e => setEdit({ ...edit, [key]: e.target.value })} />
    </Field>
  }

  return (
    <form className="pl-editor" onSubmit={event => {
      event.preventDefault()
      if (!busy) save({ ...edit, videoUrl: edit.status === 'Published' ? edit.videoUrl?.trim() || null : null })
    }}>
      <fieldset disabled={busy}>
        <div className="pl-fields">
          <Field label="Status">
            <select value={edit.status} disabled={item.status === 'Published'} onChange={e => setEdit({ ...edit, status: e.target.value as PostStatus })}>
              {['Idea', 'Planned', 'Recorded', 'Published'].map(stage => <option key={stage}>{stage}</option>)}
            </select>
          </Field>
          {!fixed && <Field label="Publication date">
            <input type="date" required min={options.startDate!} max={planDate(options.startDate!, options.days - 1)}
              value={edit.date} onChange={e => setEdit({ ...edit, date: e.target.value })} />
          </Field>}
          {edit.status !== 'Published' && <label className="pl-check">
            <input type="checkbox" checked={edit.locked} onChange={e => setEdit({ ...edit, locked: e.target.checked })} />
            Lock script and date
          </label>}
        </div>
        {edit.status === 'Published' && <>
          <Field label="Full TikTok video URL (optional)">
            <input type="url" maxLength={2000} placeholder="https://www.tiktok.com/@artist/video/…" value={edit.videoUrl ?? ''}
              readOnly={!!item.videoUrl} onChange={e => setEdit({ ...edit, videoUrl: e.target.value })} />
          </Field>
          <p className="cr-small">Publishing here records the status only. The saved script, date and linked video become read-only.</p>
        </>}
        {fixed && item.status !== 'Published' && <p className="cr-small">Save with the lock cleared before editing this script.</p>}
        {!fixed && <>
          {edit.date !== item.date && <p className="cr-small">If another editable post occupies this date, the two posts swap dates.</p>}
          {text('task', 'Video idea')}
          <div className="pl-fields">{text('hook', 'Opening line')}{text('alternateHook', 'Alternative opening')}</div>
          {edit.shots.map((shot, i) => <Field label={['Opening shot', 'Development', 'Payoff'][i]} key={i}>
            <input required maxLength={280} value={shot} onChange={e => setEdit({ ...edit, shots: edit.shots.map((s, j) => i === j ? e.target.value : s) })} />
          </Field>)}
          <div className="pl-fields">{text('caption', 'Caption')}{text('cta', 'Call to action')}</div>
          {text('hypothesis', 'What to test')}
        </>}
        <div className="cr-run">
          <Button type="submit" variant="primary" busy={busy && 'Saving…'}>Save changes</Button>
          <Button onClick={cancel}>Cancel</Button>
        </div>
      </fieldset>
    </form>
  )
}
