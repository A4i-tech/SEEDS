import { afterEach, describe, expect, it } from 'vitest'

import i18n from '@shared/i18n'
import { BarList, formatDay } from '@features/analytics/components/Charts'

describe('BarList', () => {
  it('draws every label in the primary text colour', () => {
    const { props } = BarList({ bins: [{ label: '0–1 acts', count: 1 }, { label: '2–3 acts', count: 2 }], compact: false })
    expect(props.barTextColor).toBe('var(--seeds-text-primary)')
  })
})

describe('formatDay', () => {
  afterEach(async () => {
    await i18n.changeLanguage('en')
  })

  it('formats in the app language', () => {
    expect(formatDay('2026-11-02')).toBe('Nov 2')
  })

  it('follows the language at call time', async () => {
    await i18n.changeLanguage('en-GB')
    expect(formatDay('2026-11-02')).toBe('2 Nov')
  })
})
