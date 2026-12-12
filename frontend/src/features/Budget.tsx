import type { Project } from '../api/types'
import { Empty } from '../ui'


export default function Budget(_: { project: Project }) {
  return <Empty title="Section in progress">Rates and budget summary.</Empty>
}
