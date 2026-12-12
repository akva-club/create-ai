import type { Project } from '../api/types'
import { Empty } from '../ui'

// Чат + форма підтвердженого брифу (saveBrief), історія версій.
export default function Brief(_: { project: Project }) {
  return <Empty title="Section in progress">Free-text chat, structured brief form, versions.</Empty>
}
