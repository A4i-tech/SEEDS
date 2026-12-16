import { fireEvent, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { renderWithProviders } from '../../../test-utils/renderWithProviders'
import { OriginalScan } from '@features/review/components/OriginalScan'
import { getAltRecords, getArtifactMarkdown, getSourcePdf } from '@features/review/api/review'

vi.mock('@features/review/api/review', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@features/review/api/review')>()),
  getAltRecords: vi.fn(),
  getArtifactMarkdown: vi.fn(),
  getRemediationImage: vi.fn().mockResolvedValue('blob:figure'),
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

  it('shows a figure from the alt records and adds it with its image name and alt text', async () => {
    vi.mocked(getSourcePdf).mockReturnValue(new Promise(() => {}))
    vi.mocked(getAltRecords).mockResolvedValue([{ id: 'fig-1', page: 1, image_name: 'a_1_img.jpg', alt_text: 'A circle' }])
    vi.mocked(getArtifactMarkdown).mockResolvedValue('<!-- page 1 -->\n\nFirst block\n\n<image id="fig-1"/>')
    const onInsert = vi.fn()
    const onAdd = vi.fn()
    renderWithProviders(<OriginalScan jobId="job-1" pageIndex={0} pageNum={1} hasPageImages={false} sync={sync} onInsert={onInsert} onAdd={onAdd} />)
    fireEvent.click(screen.getByRole('button', { name: 'Show OCR text' }))
    expect(await screen.findByRole('img', { name: 'A circle' })).toBeTruthy()
    fireEvent.click((await screen.findAllByRole('button', { name: 'Insert below current block' }))[1])
    expect(onAdd).toHaveBeenCalledWith('a_1_img.jpg', 'A circle')
    expect(onInsert).not.toHaveBeenCalled()
  })

  it('keeps a marker with no alt record as a plain block', async () => {
    vi.mocked(getSourcePdf).mockReturnValue(new Promise(() => {}))
    vi.mocked(getAltRecords).mockResolvedValue([])
    vi.mocked(getArtifactMarkdown).mockResolvedValue('<!-- page 1 -->\n\n<image id="gone"/>')
    const onInsert = vi.fn()
    const onAdd = vi.fn()
    renderWithProviders(<OriginalScan jobId="job-1" pageIndex={0} pageNum={1} hasPageImages={false} sync={sync} onInsert={onInsert} onAdd={onAdd} />)
    fireEvent.click(screen.getByRole('button', { name: 'Show OCR text' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Insert below current block' }))
    expect(onInsert).toHaveBeenCalledWith('<image id="gone"/>')
    expect(onAdd).not.toHaveBeenCalled()
  })
})
