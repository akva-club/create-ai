import { useState } from 'react'
import { Copy, Save } from 'lucide-react'
import { getProjectApi } from '../api/client'
import type { Project } from '../api/types'
import { errorText } from '../api/errors'
import { Empty } from '../ui'

const MAX = 4000

/** Invitation draft for one shortlisted recipient: revisions and copy; nothing is sent. */
export default function Draft({ project, reload }: { project: Project; reload(): Promise<void> }) {
  const [to, setTo] = useState<string | null>(null)
  const recipient = project.shortlist.find((x) => x.creatorId === to) ?? project.shortlist[0]
  return (
    <section className="dr" aria-label="Invitation draft">
      <h2 className="dr-h">Invitation draft</h2>
      {!recipient ? (
        <Empty title="No recipient yet">Add a creator to the shortlist to draft an invitation.</Empty>
      ) : (
        <>
          <label className="dr-to">
            To{' '}
            <select value={recipient.creatorId} onChange={(e) => setTo(e.target.value)}>
              {project.shortlist.map((x) => (
                <option key={x.creatorId} value={x.creatorId}>
                  @{x.handle}
                </option>
              ))}
            </select>
          </label>
          {/* key: another recipient gets its own editor, without the previous greeting. */}
          <Editor key={recipient.creatorId} project={project} creatorId={recipient.creatorId} reload={reload} />
        </>
      )}
    </section>
  )
}

function Editor({ project, creatorId, reload }: { project: Project; creatorId: string; reload(): Promise<void> }) {
  const revisions = project.drafts.filter((d) => d.creatorId === creatorId)
  const campaign = project.campaigns.find((c) => c.result?.invitationCreatorId === creatorId)?.result?.invitationBody
  const savedBody = revisions[0]?.body ?? ''
  const [body, setBody] = useState(savedBody || campaign || '')
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState<{ err?: boolean; text: string } | null>(null)
  const dirty = body !== savedBody

  const saveDraft = async () => {
    if (busy) return
    setBusy(true)
    setNote(null)
    try {
      await getProjectApi().saveOutreachDraft(project.id, creatorId, body)
      setNote({ text: 'Saved as a new revision.' })
    } catch (e) {
      setNote({ err: true, text: errorText(e) })
    } finally {
      await reload()
      setBusy(false)
    }
  }
  const copy = () =>
    navigator.clipboard.writeText(body).then(
      () => setNote({ text: 'Copied.' }),
      () => setNote({ err: true, text: 'Copy failed; select the text and copy it manually.' }),
    )

  return (
    <>
      <label className="sr-only" htmlFor="dr-body">
        Invitation text
      </label>
      <textarea id="dr-body" className="dr-body" value={body} maxLength={MAX} rows={8} onChange={(e) => setBody(e.target.value)} placeholder="Write the invitation. It is never sent from here." />
      <div className="dr-bar">
        <span className="muted cr-small">
          {body.length}/{MAX}
          {dirty && ' · unsaved changes'}
        </span>
        <button type="button" className="btn-ghost cr-btn" disabled={!body} onClick={copy}>
          <Copy size={14} /> Copy
        </button>
        <button type="button" className="btn-primary cr-btn" disabled={busy || !body.trim() || !dirty} onClick={saveDraft}>
          <Save size={14} /> {busy ? 'Saving…' : 'Save'}
        </button>
      </div>
      <p className={note?.err ? 'err' : 'muted cr-small'} role={note?.err ? 'alert' : 'status'}>
        {note?.text}
      </p>
      {revisions.length > 0 && (
        <details className="cr-small">
          <summary>Revisions ({revisions.length})</summary>
          <ol className="dr-revs">
            {revisions.map((r, i) => (
              <li key={r.id}>
                <button type="button" className="btn-ghost cr-btn" onClick={() => setBody(r.body)}>
                  {i ? 'Previous version' : 'Latest'} · {new Date(r.createdAt).toLocaleString('en-GB')}
                </button>
              </li>
            ))}
          </ol>
        </details>
      )}
    </>
  )
}
