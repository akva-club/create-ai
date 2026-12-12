// Music link recognition from the URL only: no network, a pure function.
// What a source can return from the browser without keys (checked 2026-12-12, CORS from localhost):
//   Spotify, YouTube, SoundCloud, TikTok: oEmbed; Audiomack: oEmbed on creators.audiomack.com;
//   Apple Music: iTunes Lookup API. Deezer, Bandcamp: CORS closed; TIDAL oEmbed returns no title.
// Players without keys: Spotify, YouTube, SoundCloud, Deezer, Apple Music, a direct audio file.

export type Source =
  | 'spotify'
  | 'apple'
  | 'youtube'
  | 'youtube-music'
  | 'soundcloud'
  | 'bandcamp'
  | 'deezer'
  | 'tidal'
  | 'audiomack'
  | 'tiktok'
  | 'file'
  | 'unknown'

export interface MusicLink {
  source: Source
  /** Source name for the badge. */
  name: string
  /** track, album, playlist, video, sound, artist, file, short link… */
  kind: string
  /** Identifier proven by the link itself; null if the URL has none (short links). */
  id: string | null
  /** Public metadata endpoint with CORS, or null. */
  meta: { url: string; via: 'oembed' | 'itunes' } | null
  /** Embedded player without keys, or null. */
  embed: { src: string; height: number } | null
}

const NAMES: Record<Source, string> = {
  spotify: 'Spotify',
  apple: 'Apple Music',
  youtube: 'YouTube',
  'youtube-music': 'YouTube Music',
  soundcloud: 'SoundCloud',
  bandcamp: 'Bandcamp',
  deezer: 'Deezer',
  tidal: 'TIDAL',
  audiomack: 'Audiomack',
  tiktok: 'TikTok',
  file: 'Audio file',
  unknown: 'Unknown source',
}

const AUDIO_EXT = /\.(mp3|wav|m4a|ogg|oga|flac|aac|opus)$/i
const e = encodeURIComponent

function link(source: Source, kind: string, id: string | null, meta: MusicLink['meta'] = null, embed: MusicLink['embed'] = null): MusicLink {
  return { source, name: NAMES[source], kind, id, meta, embed }
}

const safeDecode = (s: string) => {
  try {
    return decodeURIComponent(s)
  } catch {
    return s
  }
}

const oembed = (url: string): MusicLink['meta'] => ({ url, via: 'oembed' })

/** null for a non-HTTP/HTTPS URL or one longer than 2000 characters (the same limits as fromUrl). */
export function parseMusicLink(raw: string): MusicLink | null {
  const text = raw.trim()
  let u: URL
  try {
    u = new URL(text)
  } catch {
    return null
  }
  if (!/^https?:$/.test(u.protocol) || text.length > 2000) return null
  const host = u.hostname.toLowerCase().replace(/^(www|m)\./, '')
  // Segments stay URL-encoded: they are safe to put into player src.
  const parts = u.pathname.split('/').filter(Boolean)

  if (host === 'open.spotify.com' || host === 'play.spotify.com') {
    const p = parts[0]?.startsWith('intl-') ? parts.slice(1) : parts
    const [kind, id] = p
    if (/^[A-Za-z0-9]+$/.test(id ?? '') && ['track', 'album', 'playlist', 'artist', 'episode', 'show'].includes(kind)) {
      const canon = `https://open.spotify.com/${kind}/${id}`
      return link('spotify', kind, id, oembed(`https://open.spotify.com/oembed?url=${e(canon)}`), {
        src: `https://open.spotify.com/embed/${kind}/${id}`,
        height: kind === 'track' || kind === 'episode' ? 152 : 352,
      })
    }
    return link('spotify', 'link', null)
  }
  if (host === 'spotify.link' || host === 'spotify.app.link') return link('spotify', 'short link', null)

  if (host === 'youtube.com' || host === 'music.youtube.com' || host === 'youtu.be' || host === 'youtube-nocookie.com') {
    const source: Source = host === 'music.youtube.com' ? 'youtube-music' : 'youtube'
    const v =
      host === 'youtu.be'
        ? parts[0]
        : parts[0] === 'watch'
          ? u.searchParams.get('v')
          : ['shorts', 'embed', 'live'].includes(parts[0])
            ? parts[1]
            : null
    if (v && /^[\w-]{11}$/.test(v)) {
      // YouTube Music and youtu.be are accepted by oEmbed only as a regular watch link.
      const canon = `https://www.youtube.com/watch?v=${v}`
      return link(source, parts[0] === 'shorts' ? 'short' : 'video', v, oembed(`https://www.youtube.com/oembed?format=json&url=${e(canon)}`), {
        src: `https://www.youtube-nocookie.com/embed/${v}`,
        height: 300,
      })
    }
    const list = u.searchParams.get('list')
    if (list && /^[\w-]+$/.test(list)) {
      const canon = `https://www.youtube.com/playlist?list=${list}`
      return link(source, 'playlist', list, oembed(`https://www.youtube.com/oembed?format=json&url=${e(canon)}`), {
        src: `https://www.youtube-nocookie.com/embed/videoseries?list=${list}`,
        height: 300,
      })
    }
    return link(source, 'link', null)
  }

  if (host === 'soundcloud.com' || host === 'on.soundcloud.com') {
    if (host === 'on.soundcloud.com') return link('soundcloud', 'short link', parts[0] ?? null)
    const reserved = ['discover', 'search', 'you', 'stream', 'upload', 'charts', 'pages', 'settings']
    if (!parts.length || reserved.includes(parts[0])) return link('soundcloud', 'link', null)
    const kind = parts[1] === 'sets' && parts[2] ? 'playlist' : parts[1] ? 'track' : 'artist'
    const canon = `https://soundcloud.com/${parts.slice(0, kind === 'playlist' ? 3 : kind === 'track' ? 2 : 1).join('/')}`
    return link('soundcloud', kind, canon.slice('https://soundcloud.com/'.length), oembed(`https://soundcloud.com/oembed?format=json&url=${e(canon)}`), {
      src: `https://w.soundcloud.com/player/?url=${e(canon)}&visual=false`,
      height: kind === 'track' ? 166 : 300,
    })
  }

  if (host.endsWith('.bandcamp.com')) {
    const artist = host.slice(0, -'.bandcamp.com'.length)
    // The Bandcamp embedded player needs a numeric id that the URL lacks.
    if ((parts[0] === 'track' || parts[0] === 'album') && parts[1]) return link('bandcamp', parts[0], `${artist}/${parts[1]}`)
    return link('bandcamp', 'artist', artist)
  }

  if (host === 'deezer.com' || host === 'link.deezer.com' || host === 'deezer.page.link' || host === 'dzr.page.link') {
    if (host !== 'deezer.com') return link('deezer', 'short link', null)
    const p = /^[a-z]{2}(-[a-z]{2})?$/i.test(parts[0] ?? '') ? parts.slice(1) : parts
    const [kind, id] = p
    if (/^\d+$/.test(id ?? '') && ['track', 'album', 'playlist', 'artist'].includes(kind)) {
      return link('deezer', kind, id, null, { src: `https://widget.deezer.com/widget/dark/${kind}/${id}`, height: kind === 'track' ? 152 : 300 })
    }
    return link('deezer', 'link', null)
  }

  if (host === 'tidal.com' || host === 'listen.tidal.com') {
    const [kind, id] = parts[0] === 'browse' ? parts.slice(1) : parts
    if (id && ['track', 'album', 'playlist', 'video', 'artist'].includes(kind)) {
      // The embed.tidal.com player shows only "Try TIDAL" without a subscription, so it is not embedded.
      return link('tidal', kind, id)
    }
    return link('tidal', 'link', null)
  }

  if (host === 'music.apple.com' || host === 'itunes.apple.com' || host === 'geo.music.apple.com') {
    const hasCc = /^[a-z]{2}$/i.test(parts[0] ?? '')
    const cc = hasCc ? parts[0].toLowerCase() : 'us'
    const p = hasCc ? parts.slice(1) : parts
    const i = u.searchParams.get('i')
    // Old itunes.apple.com links look like …/id123456.
    const last = (p[p.length - 1] ?? '').replace(/^id(?=\d)/, '')
    const kind = i || p[0] === 'song' ? 'track' : ['album', 'playlist', 'artist'].includes(p[0]) ? p[0] : 'link'
    const embed = kind === 'artist' || kind === 'link' ? null : { src: `https://embed.music.apple.com/${cc}/${p.join('/')}${i ? `?i=${e(i)}` : ''}`, height: kind === 'track' ? 175 : 450 }
    if (kind === 'playlist') return link('apple', kind, last || null, null, last ? embed : null)
    const id = i && /^\d+$/.test(i) ? i : /^\d+$/.test(last) ? last : null
    if (!id) return link('apple', kind, null)
    return link('apple', kind, id, { url: `https://itunes.apple.com/lookup?id=${id}&country=${cc}`, via: 'itunes' }, embed)
  }

  if (host === 'audiomack.com') {
    const [artist, kind, slug] = parts
    if (artist && slug && ['song', 'album', 'playlist'].includes(kind)) {
      const canon = `https://audiomack.com/${artist}/${kind}/${slug}`
      // The audiomack.com/embed player stayed empty in testing, so it is not embedded.
      return link('audiomack', kind === 'song' ? 'track' : kind, `${artist}/${slug}`, oembed(`https://creators.audiomack.com/oembed?format=json&url=${e(canon)}`))
    }
    return link('audiomack', artist ? 'artist' : 'link', artist ?? null)
  }

  if (host === 'tiktok.com' || host === 'vm.tiktok.com' || host === 'vt.tiktok.com') {
    if (host !== 'tiktok.com' || parts[0] === 't') return link('tiktok', 'short link', null)
    if (parts[0]?.startsWith('@') && parts[1] === 'video' && /^\d+$/.test(parts[2] ?? '')) {
      const canon = `https://www.tiktok.com/${parts[0]}/video/${parts[2]}`
      return link('tiktok', 'video', parts[2], oembed(`https://www.tiktok.com/oembed?url=${e(canon)}`))
    }
    if (parts[0] === 'music' && parts[1]) return link('tiktok', 'sound', parts[1].match(/(\d+)$/)?.[1] ?? null)
    return link('tiktok', parts[0]?.startsWith('@') ? 'profile' : 'link', parts[0]?.startsWith('@') ? parts[0] : null)
  }

  const file = parts[parts.length - 1] ?? ''
  if (AUDIO_EXT.test(file)) return link('file', file.match(AUDIO_EXT)![1].toUpperCase(), safeDecode(file))

  return link('unknown', 'link', null)
}

export interface Meta {
  title: string | null
  artist: string | null
  cover: string | null
}

const str = (v: unknown) => (typeof v === 'string' && v.trim() ? v.trim() : null)

/** Normalizes an oEmbed / iTunes Lookup response; infers nothing. */
export function readMeta(via: 'oembed' | 'itunes', json: unknown): Meta | null {
  if (!json || typeof json !== 'object') return null
  if (via === 'itunes') {
    const r = (json as { results?: Record<string, unknown>[] }).results?.[0]
    if (!r) return null
    const art = str(r.artworkUrl100)
    return {
      title: str(r.trackName) ?? str(r.collectionName) ?? str(r.artistName),
      artist: str(r.trackName) || str(r.collectionName) ? str(r.artistName) : null,
      cover: art ? art.replace(/\/100x100bb\./, '/600x600bb.') : null,
    }
  }
  const o = json as Record<string, unknown>
  const artist = str(o.author_name)
  let title = str(o.title)
  // SoundCloud returns "Title by Author".
  if (title && artist && title.endsWith(` by ${artist}`)) title = title.slice(0, -` by ${artist}`.length)
  const cover = str(o.thumbnail_url)
  if (!title && !artist && !cover) return null
  return { title, artist, cover: cover && /^https:\/\//.test(cover) ? cover : null }
}
