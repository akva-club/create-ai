export class DomainError extends Error {
  readonly code: string

  /** Preserve a public error code and message without retaining provider payloads. */
  constructor(code: string, message: string) {
    super(message)
    this.name = 'DomainError'
    this.code = code
  }
}
