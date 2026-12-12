export type AuthProvider = 'google';

export interface SessionUser {
  id: string;
  email: string;
  displayName: string;
}

export interface SessionState {
  authenticated: boolean;
  user: SessionUser | null;
  providers: Record<AuthProvider, boolean>;
  authOrigin: string;
}
