import { beforeEach, describe, expect, it, vi } from 'vitest'

import { LONG_TIMEOUT_MS, apiClient } from '@shared/services/apiClient'
import { approveReview, getAltRecords, readRegion, uploadFigure } from '@features/review/api/review'

vi.mock('@/config/env', () => ({ API_BASE_URL: 'http://test-api' }))
vi.mock('@shared/services/apiClient', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@shared/services/apiClient')>()),
  apiClient: { post: vi.fn(), get: vi.fn(), postForm: vi.fn() },
}))

describe('review api', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('approveReview verifies with the long timeout', async () => {
    vi.mocked(apiClient.post).mockResolvedValue({ data: '' })
    await approveReview('job 1', 'T')
    expect(apiClient.post).toHaveBeenCalledWith(
      '/textbook-remediation/jobs/job%201/verify',
      { title: 'T' },
      { timeoutMs: LONG_TIMEOUT_MS },
    )
  })

  it('getAltRecords parses each JSONL line, keeping an empty alt text', async () => {
    vi.mocked(apiClient.get).mockResolvedValue({
      data: [
        JSON.stringify({ id: 'id-a', page: 1, image_name: 'a.png', alt_text: 'A plant' }),
        JSON.stringify({ id: 'id-b', page: 1, image_name: 'b.png', alt_text: '' }),
        JSON.stringify({ id: 'id-c', page: 2, image_name: 'c.png', alt_text: 'A chart' }),
      ].join('\n'),
    })
    const records = await getAltRecords('job 1')
    expect(records).toEqual([
      { id: 'id-a', page: 1, image_name: 'a.png', alt_text: 'A plant' },
      { id: 'id-b', page: 1, image_name: 'b.png', alt_text: '' },
      { id: 'id-c', page: 2, image_name: 'c.png', alt_text: 'A chart' },
    ])
    expect(apiClient.get).toHaveBeenCalledWith('/textbook-remediation/jobs/job%201/artifacts/alt')
  })

  it('uploadFigure posts the blob and page as multipart and parses the name', async () => {
    vi.mocked(apiClient.postForm).mockResolvedValue({ image_name: 'abc123def456_5_img.jpg' })
    const name = await uploadFigure('job 1', 5, new Blob(['jpeg'], { type: 'image/jpeg' }))
    expect(name).toBe('abc123def456_5_img.jpg')
    const [path, body, options] = vi.mocked(apiClient.postForm).mock.calls[0]
    expect(path).toBe('/textbook-remediation/jobs/job%201/images')
    expect(options).toEqual({ timeoutMs: LONG_TIMEOUT_MS })
    const form = body as FormData
    expect(form.get('page')).toBe('5')
    expect((form.get('file') as File).name).toBe('figure.jpg')
  })

  it('readRegion posts the crop and parses the markdown', async () => {
    vi.mocked(apiClient.postForm).mockResolvedValue({ markdown: '# Region text' })
    const markdown = await readRegion('job 1', new Blob(['jpeg'], { type: 'image/jpeg' }))
    expect(markdown).toBe('# Region text')
    const [path, body, options] = vi.mocked(apiClient.postForm).mock.calls[0]
    expect(path).toBe('/textbook-remediation/jobs/job%201/ocr-region')
    expect(options).toEqual({ timeoutMs: LONG_TIMEOUT_MS })
    expect((body as FormData).get('file')).toBeTruthy()
  })
})
