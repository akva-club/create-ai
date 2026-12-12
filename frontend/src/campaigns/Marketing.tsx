import type { Project } from '../api/types'
import { Empty } from '../common/ui'


// shortcut: the section content is not defined yet and is absent from the API contract; a placeholder, like other sections.
export default function Marketing(_: { project: Project }) {
  return <Empty title="Section in progress">Release marketing.</Empty>
}
