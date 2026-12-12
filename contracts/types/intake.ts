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
