import type { Project } from '../api/types'
import { Empty } from '../ui'

// shortcut: вміст розділу ще не визначено й у API-контракті його немає; заглушка, як в інших розділах.
export default function Marketing(_: { project: Project }) {
  return <Empty title="Section in progress">Release marketing.</Empty>
}
