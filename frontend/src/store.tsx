import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { api } from './api/client'
import type { Project, QuotaStatus } from './api/types'

interface Store {
  projects: Project[]
  project: Project | null
  quota: QuotaStatus | null
  select(id: string): void
  reload(): Promise<void>
}

const Ctx = createContext<Store | null>(null)
const CURRENT = 'akva-current'

export function StoreProvider({ children }: { children: ReactNode }) {
  const [projects, setProjects] = useState<Project[]>([])
  const [project, setProject] = useState<Project | null>(null)
  const [quota, setQuota] = useState<QuotaStatus | null>(null)
  const current = useRef(localStorage.getItem(CURRENT))

  const reload = useCallback(async () => {
    const [list, q] = await Promise.all([api.projects(), api.quota()])
    setProjects(list)
    setQuota(q)
    const id = list.some((p) => p.id === current.current) ? current.current : (list[0]?.id ?? null)
    current.current = id
    if (!id) return setProject(null)
    const p = await api.project(id)
    // Пізня відповідь попереднього проєкту не потрапляє в новий.
    if (current.current === id) setProject(p)
  }, [])

  const select = useCallback(
    (id: string) => {
      current.current = id
      localStorage.setItem(CURRENT, id)
      setProject(null)
      reload().catch(() => {})
    },
    [reload],
  )

  useEffect(() => {
    reload().catch(() => {})
  }, [reload])

  return <Ctx.Provider value={{ projects, project, quota, select, reload }}>{children}</Ctx.Provider>
}

export function useStore(): Store {
  const s = useContext(Ctx)
  if (!s) throw new Error('useStore outside StoreProvider')
  return s
}
