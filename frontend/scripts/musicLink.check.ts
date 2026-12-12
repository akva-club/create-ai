// Самоперевірка розпізнавання посилань: `npm run check:links` (Node ≥ 24 сам знімає типи).
import assert from 'node:assert/strict'
import { parseMusicLink, readMeta } from '../src/lib/musicLink.ts'

const cases: [string, string, string, string | null][] = [
  ['https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT?si=x', 'spotify', 'track', '4cOdK2wGLETKBW3PvgPWqT'],
  ['https://open.spotify.com/intl-de/album/4LH4d3cOWNNsVw41Gqt2kv', 'spotify', 'album', '4LH4d3cOWNNsVw41Gqt2kv'],
  ['https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M', 'spotify', 'playlist', '37i9dQZF1DXcBWIGoYBM5M'],
  ['https://spotify.link/abc', 'spotify', 'short link', null],
  ['https://music.apple.com/us/album/3-originals/1559523357?i=1559523359', 'apple', 'track', '1559523359'],
  ['https://music.apple.com/gb/album/3-originals/1559523357', 'apple', 'album', '1559523357'],
  ['https://music.apple.com/us/song/never-gonna-give-you-up/1559523359', 'apple', 'track', '1559523359'],
  ['https://itunes.apple.com/us/album/name/id1559523357', 'apple', 'album', '1559523357'],
  ['https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=10', 'youtube', 'video', 'dQw4w9WgXcQ'],
  ['https://youtu.be/dQw4w9WgXcQ', 'youtube', 'video', 'dQw4w9WgXcQ'],
  ['https://m.youtube.com/shorts/dQw4w9WgXcQ', 'youtube', 'short', 'dQw4w9WgXcQ'],
  ['https://music.youtube.com/watch?v=dQw4w9WgXcQ', 'youtube-music', 'video', 'dQw4w9WgXcQ'],
  ['https://music.youtube.com/playlist?list=OLAK5uy_abc', 'youtube-music', 'playlist', 'OLAK5uy_abc'],
  ['https://soundcloud.com/forss/flickermood', 'soundcloud', 'track', 'forss/flickermood'],
  ['https://soundcloud.com/forss/sets/soulhack', 'soundcloud', 'playlist', 'forss/sets/soulhack'],
  ['https://on.soundcloud.com/xyz', 'soundcloud', 'short link', 'xyz'],
  ['https://radiohead.bandcamp.com/album/kid-a-mnesia', 'bandcamp', 'album', 'radiohead/kid-a-mnesia'],
  ['https://www.deezer.com/en/track/3135556', 'deezer', 'track', '3135556'],
  ['https://link.deezer.com/s/abc', 'deezer', 'short link', null],
  ['https://tidal.com/browse/track/77640617', 'tidal', 'track', '77640617'],
  ['https://listen.tidal.com/album/77640616', 'tidal', 'album', '77640616'],
  ['https://audiomack.com/eminem/song/lose-yourself', 'audiomack', 'track', 'eminem/lose-yourself'],
  ['https://www.tiktok.com/@scout2015/video/6718335390845095173', 'tiktok', 'video', '6718335390845095173'],
  ['https://www.tiktok.com/music/original-sound-6718335390845095173', 'tiktok', 'sound', '6718335390845095173'],
  ['https://vm.tiktok.com/ZMabc/', 'tiktok', 'short link', null],
  ['https://example.com/media/My%20Song.FLAC', 'file', 'FLAC', 'My Song.FLAC'],
  ['https://example.com/page', 'unknown', 'link', null],
]
for (const [url, source, kind, id] of cases) {
  const l = parseMusicLink(url)
  assert.ok(l, url)
  assert.deepEqual([l.source, l.kind, l.id], [source, kind, id], url)
}

assert.equal(parseMusicLink('ftp://example.com/a.mp3'), null)
assert.equal(parseMusicLink('not a link'), null)
assert.equal(parseMusicLink('https://a.com/' + 'x'.repeat(2000)), null)
assert.equal(parseMusicLink('https://music.youtube.com/watch?v=dQw4w9WgXcQ')!.meta!.url, 'https://www.youtube.com/oembed?format=json&url=https%3A%2F%2Fwww.youtube.com%2Fwatch%3Fv%3DdQw4w9WgXcQ')
assert.equal(parseMusicLink('https://www.deezer.com/track/3135556')!.meta, null)

assert.deepEqual(readMeta('oembed', { title: 'Flickermood by Forss', author_name: 'Forss', thumbnail_url: 'https://i1.sndcdn.com/a.jpg' }), {
  title: 'Flickermood',
  artist: 'Forss',
  cover: 'https://i1.sndcdn.com/a.jpg',
})
assert.deepEqual(readMeta('oembed', { title: 'X', thumbnail_url: 'http://insecure/a.jpg' }), { title: 'X', artist: null, cover: null })
assert.equal(readMeta('oembed', { version: '1.0', provider_name: 'TikTok' }), null)
assert.deepEqual(readMeta('itunes', { results: [{ trackName: 'Song', artistName: 'Artist', artworkUrl100: 'https://x/100x100bb.jpg' }] }), {
  title: 'Song',
  artist: 'Artist',
  cover: 'https://x/600x600bb.jpg',
})
assert.equal(readMeta('itunes', { resultCount: 0, results: [] }), null)

console.log(`musicLink: ${cases.length} links + meta checks passed`)
