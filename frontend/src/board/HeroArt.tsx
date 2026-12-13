import { memo, type CSSProperties } from 'react'
import type { LucideIcon } from 'lucide-react'
import {
  AlarmClock,
  Aperture,
  AtSign,
  Banknote,
  CalendarCheck,
  CalendarDays,
  Camera,
  Clapperboard,
  Clock,
  Coins,
  DollarSign,
  Euro,
  Film,
  Globe,
  Hash,
  Heart,
  ListChecks,
  Megaphone,
  MessageCircle,
  Mic,
  Music,
  PiggyBank,
  Play,
  Radio,
  Receipt,
  Rocket,
  Share2,
  Sparkles,
  Star,
  Target,
  TrendingUp,
  UserPlus,
  Users,
  Video,
  Wallet,
} from 'lucide-react'
import type { BriefSection } from '../api/types'

// Section header backdrop: the section's glyphs drift across the header on three depths, like the board feed (Feed.tsx).
// Markup only; motion is CSS (.ha-i travels, its svg sways and turns), positions are deterministic.

const GLYPHS: Partial<Record<BriefSection, LucideIcon[]>> = {
  creators: [Users, Mic, Heart, AtSign, UserPlus, Star, MessageCircle, Sparkles],
  plan: [CalendarDays, Clock, CalendarCheck, ListChecks, AlarmClock, Hash, Music, Play],
  budget: [DollarSign, Euro, Coins, Banknote, Wallet, PiggyBank, Receipt, DollarSign],
  video: [Film, Clapperboard, Camera, Play, Video, Aperture, Music, Heart],
  marketing: [Megaphone, TrendingUp, Target, Radio, Share2, Globe, Rocket, Sparkles],
}
// A card cover is small: fewer glyphs; the header layout also rides on the card in flight, so it has one count.
const COUNT = { card: 18, page: 28 }

/** Deterministic pseudo-random in [0, 1) for slot i and channel k. */
const rand = (i: number, k: number): number => {
  const x = Math.sin(i * 12.9898 + k * 78.233) * 43758.5453
  return x - Math.floor(x)
}

/** card: the cover layout of a board card; without it, the page header layout (a card also carries it for its flight). */
export const HeroArt = memo(function HeroArt({ section, card }: { section: BriefSection; card?: boolean }) {
  const set = GLYPHS[section]
  if (!set) return null
  return (
    <div className={`hero-art ha-${section}${card ? ' ha-card' : ''}`} aria-hidden>
      {Array.from({ length: card ? COUNT.card : COUNT.page }, (_, i) => {
        const Icon = set[i % set.length]
        const z = i % 3
        const style = {
          '--x': `${(i * 0.618 + rand(i, 1) * 0.2) % 1}`,
          '--z': z,
          '--t': rand(i, 2),
          '--r': rand(i, 3),
        } as CSSProperties
        return (
          <span key={i} className={`ha-i ha-z${z}${i % 7 === 3 ? ' acc' : ''}`} style={style}>
            <Icon strokeWidth={1.4} />
          </span>
        )
      })}
    </div>
  )
})

/** Continue the glyph motion of one header backdrop from where another one is, so a flight hands over without a jump.
 *  Both must be HeroArt layers of the same section; a missing layer leaves the target as it is. */
export function syncArt(from: Element | null | undefined, to: Element | null | undefined): void {
  if (!from || !to) return
  const own = (el: Element): CSSAnimation[] => el.getAnimations({ subtree: true }).filter((a): a is CSSAnimation => a instanceof CSSAnimation)
  const source = own(from)
  own(to).forEach((a, i) => {
    if (source[i]) a.currentTime = source[i].currentTime
  })
}

/** Cross-fade a card's cover backdrop and the header backdrop it carries over a flight of `duration` ms: opening, the
 *  cover fades while the card is still small and the header one comes in as it grows; closing, the reverse, with the
 *  header one gone by the time the live page above it has faded. The animations hold their end state (fill: forwards);
 *  once cancelled, the card's CSS state (.open / .closing in page.css) shows the same picture. */
export function crossFadeArt(card: Element, duration: number, opening: boolean): Animation[] {
  const cover = card.querySelector('.ha-card')
  const header = card.querySelector('.hero-art:not(.ha-card)')
  if (!cover || !header) return []
  const opts: KeyframeAnimationOptions = { duration, easing: 'ease-in-out', fill: 'forwards' }
  const rest = 0.45 // the cover's resting opacity on the board (.bcard .ha-card)
  return opening
    ? [
        cover.animate([{ opacity: getComputedStyle(cover).opacity }, { opacity: 0, offset: 0.6 }, { opacity: 0 }], opts),
        header.animate([{ opacity: 0 }, { opacity: 0, offset: 0.25 }, { opacity: 1 }], opts),
      ]
    : [
        cover.animate([{ opacity: 0 }, { opacity: 0, offset: 0.35 }, { opacity: rest }], opts),
        header.animate([{ opacity: 1 }, { opacity: 1, offset: 0.25 }, { opacity: 0, offset: 0.6 }, { opacity: 0 }], opts),
      ]
}
