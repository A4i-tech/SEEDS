import { fireEvent, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { renderWithProviders } from '../../../test-utils/renderWithProviders'
import { OriginalScan } from '@features/review/components/OriginalScan'
import { getArtifactMarkdown, getSourcePdf } from '@features/review/api/review'

vi.mock('@features/review/api/review', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@features/review/api/review')>()),
  getArtifactMarkdown: vi.fn(),
  getSourcePdf: vi.fn(),
}))

const sync = { viewportRef: () => {}, onScroll: () => {} }

describe('OriginalScan OCR text', () => {
  it('shows each OCR block with an Insert button that passes the block markdown', async () => {
    vi.mocked(getSourcePdf).mockReturnValue(new Promise(() => {}))
    vi.mocked(getArtifactMarkdown).mockResolvedValue('<!-- page 1 -->\n\nFirst block\n\nSecond block')
    const onInsert = vi.fn()
    renderWithProviders(<OriginalScan jobId="job-1" pageIndex={0} pageNum={1} hasPageImages={false} sync={sync} onInsert={onInsert} />)
    fireEvent.click(screen.getByRole('button', { name: 'Show OCR text' }))
    const buttons = await screen.findAllByRole('button', { name: 'Insert below current block' })
    expect(buttons).toHaveLength(2)
    expect(screen.getByText('First block')).toBeTruthy()
    expect(screen.getByText('Second block')).toBeTruthy()
    fireEvent.click(buttons[1])
    expect(onInsert).toHaveBeenCalledWith('Second block')
  })
})
