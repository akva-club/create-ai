import type { DraftRevision, Project } from '../api/types'

/** Select one recipient's newest edit or generated invitation from the current project's history. */
export function invitationFor(
  project: Pick<Project, 'drafts' | 'campaigns'>,
  creatorId: string,
): { revisions: DraftRevision[]; savedBody: string; initialBody: string } {
  const revisions = project.drafts.filter(draft => draft.creatorId === creatorId)
  const savedBody = revisions[0]?.body ?? ''
  const initialBody = savedBody || project.campaigns.find(run =>
    run.result?.invitationCreatorId === creatorId)?.result?.invitationBody || ''
  return { revisions, savedBody, initialBody }
}
