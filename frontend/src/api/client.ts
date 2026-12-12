import type { Project, QuotaStatus } from './types'
import { liveApi } from './live'

export { DomainError } from './errors'

// Один інтерфейс для обох transports; нові операції контракту додаються сюди по мірі підключення розділів.
export interface Api {
  mode: 'live'
  projects(): Promise<Project[]>
  project(id: string): Promise<Project>
  quota(): Promise<QuotaStatus | null>
}

// shortcut: лише live transport; mock-transport додати, коли почнемо розділи без backend.
export const api: Api = liveApi
