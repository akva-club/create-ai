/** Track concurrent model operations for one API client, independently of the visible section. */
export class AiActivity {
  private pending = 0
  private readonly listeners = new Set<() => void>()

  /** Report activity without retaining the request body or result. */
  readonly active = (): boolean => this.pending > 0

  /** Listen for changes between idle and working. */
  readonly subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener)
    return () => this.listeners.delete(listener)
  }

  /** Keep the indicator visible until the last operation completes, fails or is cancelled. */
  async track<T>(request: Promise<T>): Promise<T> {
    if (++this.pending === 1) this.listeners.forEach(listener => listener())
    try {
      return await request
    } finally {
      if (--this.pending === 0) this.listeners.forEach(listener => listener())
    }
  }
}
