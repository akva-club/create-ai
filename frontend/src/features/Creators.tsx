import type { Project } from '../api/types'
import { Empty } from '../ui'


export default function Creators(_: { project: Project }) {
  return <Empty title="Section in progress">Creator search, cards, audience, shortlist.</Empty>
}
