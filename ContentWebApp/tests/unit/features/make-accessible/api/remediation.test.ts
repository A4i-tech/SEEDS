import { beforeEach, describe, expect, it, vi } from 'vitest'

import { LONG_TIMEOUT_MS, apiClient } from '@shared/services/apiClient'
import { createBook, createRemediationJob, generateBraille } from '@features/make-accessible/api/remediation'

vi.mock('@/config/env', () => ({ API_BASE_URL: 'http://test-api' }))
vi.mock('@shared/services/apiClient', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@shared/services/apiClient')>()),
  apiClient: { delete: vi.fn(), post: vi.fn(), postForm: vi.fn() },
}))

describe('remediation api', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('createRemediationJob posts the form with the long timeout', async () => {
    vi.mocked(apiClient.postForm).mockResolvedValue({ job_id: 'job-1' })
    await createRemediationJob(new File(['x'], 'book.pdf'))
    expect(apiClient.postForm).toHaveBeenCalledWith('/textbook-remediation/jobs', expect.any(FormData), {
      timeoutMs: LONG_TIMEOUT_MS,
    })
  })

  it('createBook sends every file in order with title and languages and parses the ids', async () => {
    vi.mocked(apiClient.postForm).mockResolvedValue({ book_id: 'book-1', job_ids: ['j1', 'j2'] })
    const [first, second, third] = [new File(['1'], 'a.pdf'), new File(['2'], 'b.pdf'), new File(['3'], 'c.pdf')]

    const result = await createBook([third, first, second], 'Science', 'ta')

    expect(result).toEqual({ book_id: 'book-1', job_ids: ['j1', 'j2'] })
    const [path, body, options] = vi.mocked(apiClient.postForm).mock.calls[0]
    expect(path).toBe('/textbook-remediation/books')
    expect(options).toEqual({ timeoutMs: LONG_TIMEOUT_MS })
    const form = body as FormData
    expect(form.getAll('files').map((f) => (f as File).name)).toEqual(['c.pdf', 'a.pdf', 'b.pdf'])
    expect(form.get('title')).toBe('Science')
    expect(form.get('language')).toBe('auto')
    expect(form.get('target_language')).toBe('ta')
  })

  it('generateBraille posts to the braille route and parses the job', async () => {
    vi.mocked(apiClient.post).mockResolvedValue({
      data: {
        job_id: 'job-1',
        source_name: 'book.pdf',
        language: 'kn',
        detected_language: '',
        status: 'verified',
        stage: '',
        stage_index: 0,
        stage_count: 0,
        artifacts: { brf: 'u' },
        counts: { braille_warnings: 2 },
        progress: { message: '', percent: 0 },
        draft_remediated_md: '',
        verified_at: '',
        verified_by: '',
        title: '',
        target_language: '',
        translation_error: '',
        error: '',
        created_at: '2026-01-01',
        finished_at: '',
        metrics: { total_pages: 0, processed_pages: 0, diagrams_described: 0, tables_fixed: 0, flagged_items_count: 0 },
      },
    })
    const job = await generateBraille('job 1')
    expect(apiClient.post).toHaveBeenCalledWith('/textbook-remediation/jobs/job%201/braille')
    expect(job.counts.braille_warnings).toBe(2)
  })
})
