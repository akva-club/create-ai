import type { Project } from '../api/types'
import { Empty } from '../ui'


export default function Marketing(_: { project: Project }) {
  return <Empty title="Section in progress">Release marketing.</Empty>
}
