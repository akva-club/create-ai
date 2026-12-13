import { useState, type ReactNode } from 'react'

/** Keep the saved text available when a signed image URL has expired. */
export function TikTokImage({ url, children }: { url: string | null; children: ReactNode }): ReactNode {
  const [failed, setFailed] = useState<string | null>(null)
  if (!url || url === failed) return children
  return <img src={url} alt="" loading="lazy" decoding="async" referrerPolicy="no-referrer" onError={() => setFailed(url)} />
}
