import type { Project } from '../api/types'
import { Empty } from '../ui'

// saveOutreachDraft: вибір адресата, редактор до 4000 символів, ревізії, копіювання.
export default function Draft(_: { project: Project }) {
  return <Empty title="Section in progress">Editable invitation draft.</Empty>
}
