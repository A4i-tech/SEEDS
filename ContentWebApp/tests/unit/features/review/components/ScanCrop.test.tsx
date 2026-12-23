import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { renderWithProviders } from '../../../test-utils/renderWithProviders'
import { ScanCrop } from '@features/review/components/ScanCrop'
import { readRegion, uploadFigure } from '@features/review/api/review'
import { cropToJpeg } from '@features/review/utils/cropImage'

vi.mock('@features/review/api/review', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@features/review/api/review')>()),
  uploadFigure: vi.fn(),
  readRegion: vi.fn(),
}))

vi.mock('@features/review/utils/cropImage', () => ({
  cropToJpeg: vi.fn(),
}))

vi.mock('react-image-crop', async () => {
  const React = await import('react')
  const MockCrop = ({ children, onChange }: { children: React.ReactNode; onChange: (crop: object) => void }) => {
    React.useEffect(() => {
      onChange({ x: 0, y: 0, width: 10, height: 10 })
    }, [onChange])
    return React.createElement('div', { 'data-testid': 'react-crop' }, children)
  }
  return { default: MockCrop }
})

describe('ScanCrop', () => {
  const onInsert = vi.fn()

  beforeEach(() => {
    vi.clearAllMocks()
    Object.defineProperty(document, 'fonts', {
      value: { addEventListener: vi.fn(), removeEventListener: vi.fn() },
      configurable: true,
    })
    vi.mocked(uploadFigure).mockResolvedValue('abc123_5_img.jpg')
    vi.mocked(readRegion).mockResolvedValue('# Read text')
    vi.mocked(cropToJpeg).mockResolvedValue(new Blob(['crop'], { type: 'image/jpeg' }))
  })

  const open = async () => {
    renderWithProviders(<ScanCrop jobId="job-1" pageNum={1} src="blob:page" onInsert={onInsert} />)
    const button = await screen.findByRole('button', { name: 'Add as figure' })
    await waitFor(() => expect(button).toBeEnabled())
    fireEvent.click(button)
    await screen.findByRole('dialog')
  }

  it('adds the figure with the typed alt text', async () => {
    await open()
    fireEvent.change(screen.getByRole('textbox', { name: /Alt text/ }), { target: { value: 'A diagram' } })
    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Add as figure' }))
    await waitFor(() => expect(onInsert).toHaveBeenCalledWith('![](images/abc123_5_img.jpg){alt="A diagram"}'))
    expect(uploadFigure).toHaveBeenCalledWith('job-1', 1, expect.any(Blob))
  })

  it('does not upload without alt text', async () => {
    await open()
    expect(within(screen.getByRole('dialog')).getByRole('button', { name: 'Add as figure' })).toBeDisabled()
  })

  it('reads the region text and inserts it as a block', async () => {
    renderWithProviders(<ScanCrop jobId="job-1" pageNum={1} src="blob:page" onInsert={onInsert} />)
    const button = await screen.findByRole('button', { name: 'Read text' })
    await waitFor(() => expect(button).toBeEnabled())
    fireEvent.click(button)
    await waitFor(() => expect(onInsert).toHaveBeenCalledWith('# Read text'))
    expect(cropToJpeg).toHaveBeenCalled()
    expect(readRegion).toHaveBeenCalledWith('job-1', expect.any(Blob))
  })
})
