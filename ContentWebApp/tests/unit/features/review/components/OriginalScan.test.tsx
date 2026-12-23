import { fireEvent, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { renderWithProviders } from '../../../test-utils/renderWithProviders'
import { OriginalScan } from '@features/review/components/OriginalScan'
import type { Diagram } from '@features/review/api/review'
import { getArtifactMarkdown } from '@features/review/api/review'

vi.mock('@features/review/api/review', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@features/review/api/review')>()),
  getArtifactMarkdown: vi.fn(),
  getRemediationImage: vi.fn().mockResolvedValue(new Blob()),
  getSourcePdf: vi.fn(() => new Promise(() => {})),
}))

const sync = { viewportRef: () => {}, onScroll: () => {} }

function openOcr(raw: string, pageNum = 1, figures: Diagram[] = []) {
  vi.mocked(getArtifactMarkdown).mockResolvedValue(raw)
  const onInsert = vi.fn()
  renderWithProviders(
    <OriginalScan jobId="job-1" pageNum={pageNum} figures={figures} hasPageImages={false} sync={sync} onInsert={onInsert} />,
  )
  fireEvent.click(screen.getByRole('button', { name: 'Show OCR text' }))
  return onInsert
}

describe('OriginalScan OCR text', () => {
  it('shows the blocks of the page with the same number, even when an earlier page has no OCR text', async () => {
    const onInsert = openOcr('<!-- page 1 -->\n\nOther page\n\n<!-- page 3 -->\n\nFirst block\n\nSecond block', 3)
    const buttons = await screen.findAllByRole('button', { name: 'Insert below current block' })
    expect(buttons).toHaveLength(2)
    expect(screen.queryByText('Other page')).toBeNull()
    fireEvent.click(buttons[1])
    expect(onInsert).toHaveBeenCalledWith('Second block')
  })

  it('shows a figure from the review summary and inserts it as a figure', async () => {
    const figure = { id: 'fig-1', page: 1, image_name: 'a_1_img.jpg', alt_text: 'A circle', status: 'described', needs_check: false }
    const onInsert = openOcr('<!-- page 1 -->\n\nFirst block\n\n<image id="fig-1"/>', 1, [figure])
    expect(await screen.findByRole('img', { name: 'A circle' })).toBeTruthy()
    fireEvent.click(screen.getAllByRole('button', { name: 'Insert below current block' })[1])
    expect(onInsert).toHaveBeenCalledWith('![](images/a_1_img.jpg){alt="A circle"}')
  })

  it('keeps a marker with no figure record as a plain block', async () => {
    const onInsert = openOcr('<!-- page 1 -->\n\n<image id="gone"/>')
    fireEvent.click(await screen.findByRole('button', { name: 'Insert below current block' }))
    expect(onInsert).toHaveBeenCalledWith('<image id="gone"/>')
  })
})
