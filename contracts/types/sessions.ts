export type AuthProvider = 'google';

export interface SessionUser {
  id: string;
  email: string;
  displayName: string;
}

export interface SessionState {
  authenticated: boolean;
  user: SessionUser | null;
  /** Browser storage scope for an active guest workspace. Never a credential. */
  guestId?: string;
  /** Guest history that this Google session successfully took ownership of. */
  transferredGuestId?: string;
  providers: Record<AuthProvider, boolean>;
  authOrigin: string;
}
