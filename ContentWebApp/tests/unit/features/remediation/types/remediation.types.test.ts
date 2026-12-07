import { describe, expect, it } from 'vitest'

import { failureSubtitle } from '@features/remediation/types/remediation.types'

describe('failureSubtitle', () => {
  const job = { status: 'verified', error: '', translation_error: 'Translation failed: quota' } as Parameters<typeof failureSubtitle>[0]

  it('shows the translation error on a finished job', () => {
    expect(failureSubtitle(job)).toBe('Translation failed: quota')
  })

  it('shows the job error on a failed job', () => {
    expect(failureSubtitle({ ...job, status: 'failed', error: 'OCR failed' })).toBe('OCR failed')
  })
})
