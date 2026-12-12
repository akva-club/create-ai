export class DomainError extends Error {
  readonly code: string

  /** Preserve a public error code and message without retaining provider payloads. */
  constructor(code: string, message: string, options?: ErrorOptions) {
    super(message, options)
    this.name = 'DomainError'
    this.code = code
  }
}

/** Readable message of any thrown value, for display next to the failed action. */
export const errorText = (e: unknown): string => (e instanceof Error ? e.message : String(e))
