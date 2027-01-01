import { act, waitFor } from '@testing-library/react'
import { notifications } from '@mantine/notifications'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import i18n from '@shared/i18n'
import { saveCatalogs } from '@features/jobs/api/catalog'
import { bookValue, TYPED, useChapterPicker } from '@features/jobs/hooks/useChapterPicker'
import { apiClient } from '@shared/services/apiClient'

import { renderHookWithProviders } from '../../../test-utils/renderWithProviders'

vi.mock('@mantine/notifications', () => ({ notifications: { show: vi.fn() } }))

const lists: Record<string, unknown[]> = {
  '/textbook-remediation/catalog/boards': [{ code: 'cbse', name: 'CBSE', state: null }],
  '/textbook-remediation/catalog/books': [
    { board_code: 'cbse', class: 6, subject: 'science', medium: 'english', title: 'Curiosity', edition: '2024' },
  ],
  '/textbook-remediation/catalog/chapters': [{ number: 2, title: 'Two' }, { number: 1, title: 'One' }],
}
const files = ['a', 'b', 'c'].map((id) => ({ id, name: `${id}.pdf` }))

beforeEach(() => {
  vi.clearAllMocks()
  vi.spyOn(apiClient, 'get').mockImplementation(async <T,>(path: string) => ({ data: { data: lists[path] } as T }))
})

describe('useChapterPicker', () => {
  it('maps files to chapters by order and leaves a file with no title unmapped', async () => {
    const { result } = renderHookWithProviders(() => useChapterPicker(files, true))
    act(() =>
      result.current.choose({ board: 'cbse', klass: '6', subject: 'science', book: bookValue('english', 'Curiosity', '2024') }),
    )

    await waitFor(() => expect(result.current.catalogs[0]?.title).toBe('One'))
    expect(result.current.catalogs.map((c) => c?.number)).toEqual([1, 2, undefined])

    act(() => result.current.edit('c', { choice: TYPED, number: 9, title: ' Nine ' }))
    expect(result.current.catalogs[2]).toMatchObject({ number: 9, title: 'Nine', board_code: 'cbse', class: 6 })
  })

  it('names the files whose chapter was not saved and does not reject', async () => {
    const put = vi.spyOn(apiClient, 'put').mockRejectedValueOnce(new Error('down')).mockResolvedValue({ data: {} })
    const chapter = { number: 1 } as never
    const uploaded = [new File(['x'], 'a.pdf'), new File(['x'], 'b.pdf'), new File(['x'], 'c.pdf')]

    await saveCatalogs(['j1', 'j2', 'j3'], uploaded, [chapter, chapter, null])

    expect(put.mock.calls.map(([path]) => path)).toEqual([
      '/textbook-remediation/jobs/j1/catalog',
      '/textbook-remediation/jobs/j2/catalog',
    ])
    expect(notifications.show).toHaveBeenCalledWith({
      color: 'red',
      message: i18n.t('chapters.saveFailed', { names: 'a.pdf' }),
    })
  })
})
