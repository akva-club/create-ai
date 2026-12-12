import type { Project } from '../api/types'
import { Empty } from '../ui'

// setCreatorRate: ставки EUR, серверний Budget summary.
export default function Budget(_: { project: Project }) {
  return <Empty title="Section in progress">Rates and budget summary.</Empty>
}
