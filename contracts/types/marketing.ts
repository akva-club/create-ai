/** A generated hypothesis, separate from observations and reported outcomes. */
export interface MarketingStrategy {
  positioning: string
  audiences: { listeners: string; motivation: string; channel: string; hook: string }[]
  geography: string
  before: string
  launch: string
  followUp: string
  participation: string
  grassroots: string
  conversion: string
  organic: string
  paid: string
  measurement: string
  press: string
  pitch: string
  ad: string
  caption: string
  cta: string
}

export type MarketingChannel = 'Playlist' | 'Press' | 'Community' | 'Social' | 'Radio' | 'Submissions' | 'Brand' | 'Sync' | 'Similar artists' | 'Trends' | 'Mentions'
export type PlacementStage = 'Saved' | 'Ready' | 'Contacted' | 'Replied' | 'Placed' | 'Declined'

export interface MarketingSearch {
  jobId: string
  channel: MarketingChannel
  query: string
  automatic: boolean
  status: string
  message: string
  createdAt: string
  skipped: number
}

export interface Placement {
  stage: PlacementStage
  costMinor: number | null
  notes: string
  pitch: string
}

export interface Opportunity {
  captureId: string
  title: string
  url: string
  observedAt: string
  channel: MarketingChannel
  matches: string[]
  releaseMatches: string[]
  tactics: { label: string; excerpt: string }[]
  score: number
  contact: string | null
  submissionCue: boolean
  excerpt: string
  priceExcerpt: string | null
  placement: Placement | null
}

export interface DailyResult {
  action: 'result'
  channel: string
  day: string
  spendMinor: number
  impressions: number | null
  reactions: number | null
  shares: number | null
  clicks: number | null
  listeners: number | null
  mentions: number | null
  soundUses: number | null
  playlistAdds: number | null
}

export interface ListeningPage {
  id: string
  channel: string
  briefVersion: number
  path: string
  destinations: { service: string; url: string; clicks: number }[]
}

export interface MarketingWorkspace {
  briefId: string
  plan: { createdAt: string; strategy: MarketingStrategy } | null
  searches: MarketingSearch[]
  opportunities: Opportunity[]
  results: DailyResult[]
  links: ListeningPage[]
}

export type MarketingAction =
  | { action: 'generate' }
  | { action: 'discover'; key: string; target: string; channel: MarketingChannel; automatic: boolean }
  | ({ action: 'placement'; captureId: string } & Placement)
  | DailyResult
  | { action: 'publish'; key: string; channel: string; urls: string[] }
  | { action: 'disable'; pageId: string }
