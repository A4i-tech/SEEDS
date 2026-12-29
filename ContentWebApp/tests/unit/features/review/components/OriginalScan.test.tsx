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

  it('replaces every known image marker in a block and drops the unknown ones', async () => {
    const figure = { id: 'fig-1', page: 1, image_name: 'a_1_img.jpg', alt_text: 'A circle', status: 'described', needs_check: false }
    const raw = '<!-- page 1 -->\n\nFig. <image id="fig-1"/> and <image id=\'gone\' />\n\n<image id="gone"/>\n\n<image id="nameless"/>'
    const onInsert = openOcr(raw, 1, [figure, { ...figure, id: 'nameless', image_name: '' }])
    const button = await screen.findByRole('button', { name: 'Insert below current block' })
    fireEvent.click(button)
    expect(onInsert).toHaveBeenCalledWith('Fig. ![](images/a_1_img.jpg){alt="A circle"} and')
  })

  it('keeps a formula with a blank line in one block and shows what it inserts', async () => {
    const onInsert = openOcr('<!-- page 1 -->\n\n$$\na\n\nb\n$$\n\n<b>x</b> <!-- note -->')
    const [math, tags] = await screen.findAllByRole('button', { name: 'Insert below current block' })
    expect(math).toHaveAccessibleDescription(/^\$\$\s+a\s+b\s+\$\$$/)
    expect(tags).toHaveAccessibleDescription('<b>x</b> <!-- note -->')
    fireEvent.click(math)
    expect(onInsert).toHaveBeenCalledWith('$$\na\n\nb\n$$')
  })

  it('says when the page has no OCR text', async () => {
    openOcr('<!-- page 1 -->\n\nText', 2)
    expect(await screen.findByText('No OCR text for this page.')).toBeTruthy()
  })
})
