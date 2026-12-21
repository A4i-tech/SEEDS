import { beforeEach, describe, expect, it, vi } from 'vitest'

import { apiClient } from '@shared/services/apiClient'
import { createModelConfig, listModelConfigs, updateModelConfig } from '@features/model-config/api/modelConfig'

vi.mock('@/config/env', () => ({ API_BASE_URL: 'http://test-api' }))
vi.mock('@shared/services/apiClient', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@shared/services/apiClient')>()),
  apiClient: { get: vi.fn(), post: vi.fn(), put: vi.fn(), delete: vi.fn() },
}))

const item = {
  config_id: 'c1',
  language: 'kn',
  subject: null,
  tasks: { ocr: { engine: 'mistral', model: 'm', base_url: null, api_key_masked: '****abcd' } },
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
}

describe('model config api', () => {
  beforeEach(() => vi.clearAllMocks())

  it('parses the list items', async () => {
    vi.mocked(apiClient.get).mockResolvedValue({ data: { items: [item] } })
    expect(await listModelConfigs()).toEqual([item])
    expect(apiClient.get).toHaveBeenCalledWith('/textbook-remediation/model-configs')
  })

  it('rejects a response with an unknown task name', async () => {
    vi.mocked(apiClient.get).mockResolvedValue({ data: { items: [{ ...item, tasks: { bogus: item.tasks.ocr } }] } })
    await expect(listModelConfigs()).rejects.toThrow()
  })

  it('rejects a response that exposes no masked key field', async () => {
    const { api_key_masked: _omit, ...task } = item.tasks.ocr
    vi.mocked(apiClient.post).mockResolvedValue({ data: { ...item, tasks: { ocr: task } } })
    await expect(createModelConfig({ language: 'kn', tasks: {} })).rejects.toThrow()
  })

  it('sends only tasks on update', async () => {
    vi.mocked(apiClient.put).mockResolvedValue({ data: item })
    await updateModelConfig('c 1', { ocr: { model: 'm' } })
    expect(apiClient.put).toHaveBeenCalledWith('/textbook-remediation/model-configs/c%201', { tasks: { ocr: { model: 'm' } } })
  })
})
