import type { ReactNode, SyntheticEvent } from 'react'

/** Display a bundled 4:3 flag next to a country label, using a neutral flag for unknown codes. */
export function CountryFlag({ code }: { code: string }): ReactNode {
  const flag = /^[A-Z]{2}$/.test(code) ? code.toLowerCase() : 'xx'
  return <img src={`/flags/${flag}.svg`} alt="" loading="lazy"
    onError={(event: SyntheticEvent<HTMLImageElement>): void => {
      if (!event.currentTarget.src.endsWith('/flags/xx.svg')) event.currentTarget.src = '/flags/xx.svg'
    }} />
}
