/** A readable explanation of a machine warning or error code. */
export interface Notice {
  code: string
  tone: 'warn' | 'info' | 'err'
  title: string
  detail: string
}

type Text = Omit<Notice, 'code'>

const NOTICES: Record<string, Text> = {
  INSUFFICIENT_SAMPLE: {
    tone: 'warn',
    title: 'Not enough recent videos',
    detail: 'Engagement needs at least 3 videos from the last 30 days with full stats.',
  },
  VIDEO_PAGE_INCOMPLETE: {
    tone: 'info',
    title: 'Recent videos may be incomplete',
    detail: 'Only the first page of videos was read, so some videos from the last 30 days may be missing.',
  },
  AUDIENCE_UNVERIFIED: {
    tone: 'info',
    title: 'Audience not analysed',
    detail: 'Where the followers live is unknown until the audience is checked.',
  },
  ACCOUNT_PRIVATE: { tone: 'warn', title: 'Private account', detail: 'The creator’s videos are hidden.' },
  RATE_LIMITED: { tone: 'warn', title: 'Too many requests', detail: 'The data provider asked to slow down. Try again later.' },
  UPSTREAM_TIMEOUT: { tone: 'warn', title: 'Provider timed out', detail: 'The data provider did not answer in time.' },
  UPSTREAM_UNAVAILABLE: { tone: 'warn', title: 'Provider unavailable', detail: 'The data provider could not be reached.' },
  SCHEMA_CHANGED: { tone: 'err', title: 'Unexpected provider data', detail: 'The data provider returned a format the app does not understand.' },
  QUOTA_EXCEEDED: { tone: 'err', title: 'Credit limit reached', detail: 'No provider credits are left for this request.' },
  PROVIDER_NOT_CONFIGURED: { tone: 'err', title: 'Provider not configured', detail: 'No data provider key is set up.' },
}

/** "SOME_CODE" -> "Some code", for codes without a written explanation. */
export const humanize = (code: string) => code.charAt(0) + code.slice(1).toLowerCase().replaceAll('_', ' ')

/** Explain a code; `override` replaces the default wording for a specific context. */
export function notice(code: string, override: Partial<Text> = {}): Notice {
  return { code, ...(NOTICES[code] ?? { tone: 'warn', title: humanize(code), detail: '' }), ...override }
}
