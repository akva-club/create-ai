import type { BriefSection, Promotion, ReleaseBrief } from './briefs';

export interface IntakeMessage {
  role: 'user' | 'assistant';
  content: string;
}

export interface ArtistSource {
  title: string;
  url: string;
  observedAt: string;
  excerpt: string;
}

export interface ArtistSearch {
  jobId: string | null;
  target: string;
  /** A nonempty code ends polling. Continue immediately with provider metadata. */
  code: string;
  message: string;
}

export interface SourceObservation {
  kind: 'track' | 'video' | 'tiktok_profile';
  provider: string;
  url: string;
  retrievedAt: string;
  title: string | null;
  artist: string | null;
  coverUrl: string | null;
  album: string | null;
  genre: string | null;
  durationMs: number | null;
  releaseDate: string | null;
  handle: string | null;
  providerId: string | null;
  bio: string | null;
  followerCount: string | null;
  artistRole: 'performer' | 'uploader' | 'unknown';
  description: string | null;
  trackId: string | null;
  missingFields: string[];
  artistSources?: ArtistSource[];
  /** Language, genre, mood and themes read from an unrecognized upload's lyrics. */
  lyricsSummary?: string | null;
}

export interface IntakeRequest {
  messages: IntakeMessage[];
  sourceToken?: string;
  section?: BriefSection;
  allowPaidSources?: boolean;
}

export interface IntakeResponse {
  task: 'release_planning' | 'creator_analysis' | 'clarification';
  reply: string;
  model: string;
  source: SourceObservation | null;
  sourceToken: string | null;
  brief: ReleaseBrief | null;
  projectId: string | null;
  revisionId: string | null;
  conversationId: string | null;
}

/** Steps of a campaign brief, in order; each step is one model call of at most a minute. */
export type BriefDraftStep = 'market' | 'idea' | 'launch' | 'content';

/** Finished parts of a campaign brief, keyed by step; field names match the final brief. */
export interface BriefDraftParts {
  market?: Pick<ReleaseBrief, 'genre' | 'keywords' | 'languages' | 'targetCountries' | 'targetRegion'>;
  idea?: Pick<ReleaseBrief, 'freeText' | 'budgetMinor' | 'reserveBps' | 'estimate'>;
  launch?: Pick<ReleaseBrief['actions'], 'creators' | 'plan' | 'budget'>;
  content?: Pick<ReleaseBrief['actions'], 'video' | 'marketing'>;
}

/** An unfinished campaign brief: send `token` to run the `next` step. */
export interface BriefDraft {
  token: string;
  promotion: Promotion | null;
  research: ArtistSearch | null;
  /** Set while an untagged upload waits for its transcript to search a sung line. */
  waiting?: 'lyrics' | null;
  source: SourceObservation;
  steps: BriefDraftStep[];
  parts: BriefDraftParts;
  next: BriefDraftStep;
}

/** Start with the link messages or an uploaded song, or continue with a draft token; only one. */
export type BriefDraftRequest =
  | { messages: IntakeMessage[]; allowPaidSources?: boolean }
  | { uploadId: string }
  | { draftToken: string; promotion?: Promotion; researchAction?: 'retry' | 'skip' };

/** Either the draft to continue or the finished answer. */
export type BriefDraftResponse = { draft: BriefDraft } | { result: IntakeResponse };

/** A fact the user stated; `quote` holds their words, null when they typed the value. */
export interface ConversationFact {
  key: 'goal' | 'niche' | 'region' | 'available_time' | 'budget';
  value: string;
  quote: string | null;
  edited: boolean;
}

export interface ConversationMessage extends IntakeMessage {
  /** The model that wrote an assistant message; null for user and imported messages. */
  model: string | null;
}

export interface ConversationSummary {
  id: string;
  title: string;
  createdAt: string;
  updatedAt: string;
  messageCount: number;
}

/** An account conversation; the last source is the one of the latest turn that had one. */
export interface Conversation extends ConversationSummary {
  task: IntakeResponse['task'] | null;
  messages: ConversationMessage[];
  facts: ConversationFact[];
  sources: SourceObservation[];
  askedQuestions: string[];
  release: IntakeResponse | null;
}
