import { fireEvent, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { renderWithProviders } from '../../../test-utils/renderWithProviders'
import { DraftPage } from '@features/review/components/DraftPage'
import { getAltRecords, getRemediationImage } from '@features/review/api/review'

vi.mock('@features/review/api/review', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@features/review/api/review')>()),
  getRemediationImage: vi.fn(),
  getAltRecords: vi.fn().mockResolvedValue([]),
}))

describe('DraftPage figure tray', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    Object.defineProperty(document, 'fonts', {
      value: { addEventListener: vi.fn(), removeEventListener: vi.fn() },
      configurable: true,
    })
    vi.mocked(getRemediationImage).mockResolvedValue('blob:figure')
  })

  it('adds a figure that is not on the page from the tray', async () => {
    vi.mocked(getAltRecords).mockResolvedValue([{ id: 'f-1', page: 1, image_name: 'gone.png', alt_text: 'A missing figure' }])
    const onChange = vi.fn()
    renderWithProviders(<DraftPage jobId="job-1" page={1} markdown={'<!-- page 1 -->\n\nText'} ariaLabel="Draft" onChange={onChange} />)
    fireEvent.click(await screen.findByRole('button', { name: 'Add to page' }))
    expect(onChange).toHaveBeenLastCalledWith('<!-- page 1 -->\n\n![](images/gone.png){alt="A missing figure"}\n\nText')
  })

  it('does not list a figure that is already on the page', async () => {
    vi.mocked(getAltRecords).mockResolvedValue([{ id: 'f-1', page: 1, image_name: 'p-1.png', alt_text: 'A plant' }])
    renderWithProviders(<DraftPage jobId="job-1" page={1} markdown={'<!-- page 1 -->\n\n![](images/p-1.png){alt="A plant"}'} ariaLabel="Draft" onChange={vi.fn()} />)
    expect(await screen.findByLabelText('Alt text')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Add to page' })).toBeNull()
  })

  it('removing a figure returns it to the tray', async () => {
    vi.mocked(getAltRecords).mockResolvedValue([{ id: 'f-1', page: 1, image_name: 'p-1.png', alt_text: 'A plant' }])
    const onChange = vi.fn()
    renderWithProviders(<DraftPage jobId="job-1" page={1} markdown={'<!-- page 1 -->\n\n![](images/p-1.png){alt="A plant"}'} ariaLabel="Draft" onChange={onChange} />)
    expect(screen.queryByRole('button', { name: 'Add to page' })).toBeNull()
    fireEvent.click(await screen.findByRole('button', { name: 'Remove' }))
    expect(onChange).toHaveBeenLastCalledWith('<!-- page 1 -->')
    expect(await screen.findByRole('button', { name: 'Add to page' })).toBeTruthy()
  })
})
