export interface IntakeMessage {
  role: 'user' | 'assistant';
  content: string;
}

export interface SourceObservation {
  kind: 'track' | 'tiktok_profile';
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
  missingFields: string[];
}

export interface IntakeResponse {
  task: 'release_planning' | 'creator_analysis' | 'clarification';
  reply: string;
  model: string;
  source: SourceObservation | null;
}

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
}
