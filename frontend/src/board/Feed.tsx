import { memo, type CSSProperties } from 'react'

// Background UGC "feed": skeletons of short vertical clips, tracks and comments.
// Markup only; motion is a CSS transform animation in .feed-track (outside .board, on the compositor).

const Note = () => (
  <svg viewBox="0 0 16 16" aria-hidden>
    <path d="M6 12.5V3.5l7-1.5v9" />
    <circle cx="4.3" cy="12.5" r="1.7" />
    <circle cx="11.3" cy="11" r="1.7" />
  </svg>
)
const Heart = () => (
  <svg viewBox="0 0 16 16" aria-hidden>
    <path d="M8 13.5S2.5 10 2.5 6.2A2.7 2.7 0 0 1 8 4.8a2.7 2.7 0 0 1 5.5 1.4C13.5 10 8 13.5 8 13.5Z" />
  </svg>
)
const wave = (seed: number, n = 34) =>
  Array.from({ length: n }, (_, i) => <i key={i} style={{ height: `${22 + 78 * Math.abs(Math.sin(i * 0.9 + seed) * Math.cos(i * 0.37 + seed * 2))}%` }} />)

const Clip = ({ s }: { s: number }) => (
  <div className="fp fclip">
    <b className="fplay" />
    <div className="frail">
      <i className="fav acc" />
      <Heart />
      <i />
      <i />
      <b className="fdisc" />
    </div>
    <div className="fcap">
      <i style={{ width: '42%' }} />
      <i style={{ width: `${62 + (s % 3) * 9}%` }} />
      <div className="fsound">
        <Note />
        <i />
      </div>
    </div>
  </div>
)

const Track = ({ s }: { s: number }) => (
  <div className="fp ftrack">
    <div className="frow">
      <div className="fsleeve">
        <b className="fdisc" />
        <i />
      </div>
      <div className="flines">
        <i style={{ width: '70%' }} />
        <i style={{ width: '44%' }} />
      </div>
      <Note />
    </div>
    <div className="fwave">{wave(s)}</div>
  </div>
)

const Comments = ({ s }: { s: number }) => (
  <div className="fp fcomments">
    {[0, 1, 2].map((k) => (
      <div className="frow" key={k}>
        <i className={k === s % 3 ? 'fav acc' : 'fav'} />
        <div className="flines">
          <i style={{ width: `${30 + ((k + s) % 3) * 12}%` }} />
          <i style={{ width: `${88 - k * 14}%` }} />
        </div>
        <Heart />
      </div>
    ))}
  </div>
)

const Grid = () => (
  <div className="fp fgrid">
    {[0, 1, 2].map((k) => (
      <div key={k}>
        <b />
        <i />
      </div>
    ))}
  </div>
)

const Stats = ({ s }: { s: number }) => (
  <div className="fp fstats">
    <div className="flines">
      <i style={{ width: '36%' }} />
      <i className="fbig" style={{ width: '52%' }} />
    </div>
    <div className="fbars">
      {Array.from({ length: 12 }, (_, i) => (
        <i key={i} className={i === 8 + (s % 3) ? 'acc' : undefined} style={{ height: `${18 + 70 * Math.abs(Math.sin(i * 0.55 + s))}%` }} />
      ))}
    </div>
  </div>
)

const Sound = () => (
  <div className="fp fsoundcard">
    <div className="fsleeve">
      <i />
    </div>
    <div className="flines">
      <i style={{ width: '64%' }} />
      <i style={{ width: '40%' }} />
      <b className="fpill acc" />
    </div>
  </div>
)

const KINDS = [Clip, Track, Comments, Grid, Stats, Clip, Sound, Track]
const COLS = 6

// Two identical copies of the content: the animation to translateY(-50%) loops without a seam.
const column = (c: number) => {
  const items = Array.from({ length: 7 }, (_, n) => {
    const K = KINDS[(n * 3 + c * 5) % KINDS.length]
    return <K key={n} s={c * 7 + n} />
  })
  return (
    <div className="feed-col" key={c} style={{ '--c': c } as CSSProperties}>
      <div className="feed-track">
        <div className="feed-batch">{items}</div>
        <div className="feed-batch">{items}</div>
      </div>
    </div>
  )
}

export const Feed = memo(function Feed() {
  return (
    <div className="feed" aria-hidden>
      <div className="feed-scene">{Array.from({ length: COLS }, (_, c) => column(c))}</div>
    </div>
  )
})
