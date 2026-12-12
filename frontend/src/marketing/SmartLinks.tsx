import { useRef, useState, type ReactNode } from 'react'
import { Button, Field, Section } from '../common/ui'
import { CopyText, type WorkspaceProps } from './controls'

/** Require an explicit publication action for a public, revocable listening page. */
export function SmartLinks({ project, data, busy, save }: WorkspaceProps): ReactNode {
  const [channel, setChannel] = useState('')
  const [destinations, setDestinations] = useState(project.sourceUrl ?? '')
  const [confirm, setConfirm] = useState('')
  const retry = useRef<{ input: string; key: string } | null>(null)
  const urls = destinations.split('\n').map(line => line.trim()).filter(Boolean)

  /** Preserve a publication key until a confirmed response or a changed payload. */
  async function publish(): Promise<void> {
    const input = JSON.stringify([channel, urls])
    if (retry.current?.input !== input) retry.current = { input, key: crypto.randomUUID() }
    if (await save({ action: 'publish', channel, urls, key: retry.current.key })) {
      retry.current = null
      setChannel('')
    }
  }

  return <Section title="Smart links">
    <p>Publish a listening page per channel to compare outbound clicks.</p>
    <form className="mk-stack" onSubmit={event => { event.preventDefault(); void publish() }}>
      <Field label="Private channel label"><input required value={channel} maxLength={80} onChange={event => setChannel(event.target.value)} placeholder="TikTok bio" /></Field>
      <Field label="Track URLs · one per line, up to five services">
        <textarea required value={destinations} rows={4} maxLength={10005} onChange={event => setDestinations(event.target.value)} />
      </Field>
      <p className="cr-small">Spotify, YouTube, Apple Music, SoundCloud or TikTok. Anyone with the link can see the artist, title and destinations. Check that each URL belongs to this release.</p>
      <div><Button type="submit" variant="primary" disabled={!!busy || !channel.trim() || !urls.length || urls.length > 5}>Publish smart link</Button></div>
    </form>
    {data.links.map(link => <article className="cr-card" key={link.id}>
      <strong>{link.channel} · Brief {link.briefVersion}</strong>
      <a href={link.path} target="_blank" rel="noreferrer">{location.origin + link.path}</a>
      {link.destinations.map(dest => <span className="cr-small" key={dest.service}>{dest.service} · {dest.clicks} clicks · {dest.url}</span>)}
      <div className="cr-run"><CopyText text={location.origin + link.path} />
        {confirm === link.id ? <>
          <Button disabled={!!busy} onClick={() => save({ action: 'disable', pageId: link.id })}>Confirm disable</Button>
          <Button onClick={() => setConfirm('')}>Cancel</Button>
        </> : <Button onClick={() => setConfirm(link.id)}>Disable link</Button>}
      </div>
    </article>)}
  </Section>
}
