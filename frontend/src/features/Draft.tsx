import type { Project } from '../api/types'
import { Empty } from '../ui'


export default function Draft(_: { project: Project }) {
  return <Empty title="Section in progress">Editable invitation draft.</Empty>
}
