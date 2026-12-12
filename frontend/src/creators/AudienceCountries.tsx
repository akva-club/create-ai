import { useState } from 'react'
import type { CountryShare } from '../api/types'
import { pct } from '../common/format'

const TOP = 5
const REGIONS = new Intl.DisplayNames(['en'], { type: 'region' })
const ISO_CODE = /^[A-Z]{2}$/

/** English country name for an ISO 3166-1 alpha-2 code; the code itself when unknown. */
function countryName(code: string): string {
  try {
    return REGIONS.of(code) ?? code
  } catch {
    return code
  }
}

/** Bundled SVG flag (public/flags, flag-icons 4:3); the neutral "xx" flag for unknown codes. */
const flagUrl = (code: string) => `/flags/${ISO_CODE.test(code) ? code.toLowerCase() : 'xx'}.svg`

/** Country flag; the name and share appear on hover or keyboard focus. */
function Flag({ country }: { country: CountryShare }) {
  const label = `${countryName(country.countryCode)} · ${pct(country.share)}`
  return (
    <span className="aud-flag" role="img" aria-label={label} data-tip={label} tabIndex={0}>
      <img
        src={flagUrl(country.countryCode)}
        alt=""
        loading="lazy"
        onError={(e) => {
          if (!e.currentTarget.src.endsWith('/flags/xx.svg')) e.currentTarget.src = flagUrl('')
        }}
      />
    </span>
  )
}

/** Audience countries: the largest shares with bars, the rest behind a toggle. Input is sorted by share. */
export default function AudienceCountries({ countries }: { countries: CountryShare[] }) {
  const [open, setOpen] = useState(false)
  if (!countries.length) return <p className="muted cr-small">The provider reported no countries.</p>
  const top = countries.slice(0, TOP)
  const rest = countries.slice(TOP)
  const restShare = rest.reduce((sum, c) => sum + c.share, 0)
  return (
    <div className="aud">
      <ul className="aud-top">
        {top.map((c) => (
          <li key={c.countryCode}>
            <Flag country={c} />
            <span className="aud-bar" aria-hidden>
              <i style={{ width: `${Math.min(c.share, 1) * 100}%` }} />
            </span>
            <b>{pct(c.share)}</b>
          </li>
        ))}
      </ul>
      {rest.length > 0 && (
        <>
          <button type="button" className="btn-ghost aud-more" aria-expanded={open} onClick={() => setOpen(!open)}>
            {open ? 'Show fewer countries' : `+${rest.length} more ${rest.length === 1 ? 'country' : 'countries'} · ${pct(restShare)}`}
          </button>
          {open && (
            <ul className="aud-rest">
              {rest.map((c) => (
                <li key={c.countryCode}>
                  <Flag country={c} />
                  <span>{pct(c.share)}</span>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </div>
  )
}
