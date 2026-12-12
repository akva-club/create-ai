import type { Project } from '../api/types'
import { Empty } from '../ui'

// generateCampaign: timeline 7 днів, 2 storyboard, режим генерації OLLAMA/TEMPLATE_FALLBACK.
export default function Plan(_: { project: Project }) {
  return <Empty title="Section in progress">7-day plan and two scripts.</Empty>
}
