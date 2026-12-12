import { useCallback, useEffect, useRef, useState } from 'react'
import { getApiClient } from '../api/client'
import { errorText } from '../api/errors'
import type { Project } from '../api/types'

export interface ProjectState {
  project: Project | null
  error: string | null
  reload(): Promise<void>
  accept(project: Project): void
}

/** Read the release's saved project; a late response for a previous project ID is ignored. */
export function useProject(projectId: string | null): ProjectState {
  const [project, setProject] = useState<Project | null>(null)
  const [error, setError] = useState<string | null>(null)
  const current = useRef(projectId)
  current.current = projectId

  const accept = useCallback((next: Project): void => {
    if (current.current === next.id) {
      setProject(next)
      setError(null)
    }
  }, [])

  const reload = useCallback(async (): Promise<void> => {
    const want = current.current
    if (!want) return
    try {
      const p = await getApiClient().project(want)
      if (current.current === want) accept(p)
    } catch (e) {
      if (current.current === want) setError(errorText(e))
    }
  }, [accept])

  useEffect(() => {
    setProject(null)
    setError(null)
    void reload()
  }, [projectId, reload])

  return { project, error, reload, accept }
}
