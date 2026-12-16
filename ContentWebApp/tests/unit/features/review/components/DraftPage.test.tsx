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
vi.mock('@features/review/components/MarkdownEditor', () => ({
  MarkdownEditor: ({ value }: { value: string }) => (
    <div data-testid="editor">
      {value}
    </div>
  ),
}))

const markdown = 'Intro\n\n![A plant](images/p-1.png)\n\nOutro'

describe('DraftPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    Object.defineProperty(document, 'fonts', {
      value: { addEventListener: vi.fn(), removeEventListener: vi.fn() },
      configurable: true,
    })
    vi.mocked(getRemediationImage).mockResolvedValue('blob:figure')
    vi.mocked(getAltRecords).mockResolvedValue([])
  })

  it('places the figure between the text around it', () => {
    renderWithProviders(<DraftPage jobId="job-1" page={1} markdown={markdown} ariaLabel="Draft" onChange={vi.fn()} />)
    const editors = screen.getAllByTestId('editor')
    expect(editors.map((editor) => editor.textContent)).toEqual(['Intro', 'Outro'])
    const figure = screen.getByLabelText('Alt text')
    expect(editors[0].compareDocumentPosition(figure) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(figure.compareDocumentPosition(editors[1]) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('writes an edited alt text back into the page markdown', () => {
    const onChange = vi.fn()
    renderWithProviders(<DraftPage jobId="job-1" page={1} markdown={markdown} ariaLabel="Draft" onChange={onChange} />)
    const alt = screen.getByLabelText('Alt text')
    fireEvent.change(alt, { target: { value: 'A fern' } })
    fireEvent.blur(alt)
    expect(onChange).toHaveBeenCalledWith('Intro\n\n![A fern](images/p-1.png)\n\nOutro')
  })

  it('does not report a change when the field is left as it was', () => {
    const onChange = vi.fn()
    renderWithProviders(<DraftPage jobId="job-1" page={1} markdown={markdown} ariaLabel="Draft" onChange={onChange} />)
    fireEvent.blur(screen.getByLabelText('Alt text'))
    expect(onChange).not.toHaveBeenCalled()
  })
})

describe('DraftPage math blocks', () => {
  beforeEach(() => {
    Object.defineProperty(document, 'fonts', {
      value: { addEventListener: vi.fn(), removeEventListener: vi.fn() },
      configurable: true,
    })
  })

  it('draws display math and opens the formula editor on click', async () => {
    const { container } = renderWithProviders(
      <DraftPage jobId="job-1" page={1} markdown={'$$a = b$$'} ariaLabel="Draft" onChange={vi.fn()} />,
    )
    expect(container.querySelector('.katex-display')).toBeTruthy()
    expect(screen.queryByLabelText('Edit math as text')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: /Edit formula/ }))
    expect(((await screen.findByLabelText('Formula (LaTeX)')) as HTMLTextAreaElement).value).toBe('a = b')
  })
})

describe('DraftPage reorder', () => {
  beforeEach(() => {
    Object.defineProperty(document, 'fonts', {
      value: { addEventListener: vi.fn(), removeEventListener: vi.fn() },
      configurable: true,
    })
  })

  it('renders blocks in the given order', () => {
    renderWithProviders(<DraftPage jobId="job-1" page={1} markdown={'First\n\nSecond'} ariaLabel="Draft" onChange={vi.fn()} />)
    const editors = screen.getAllByTestId('editor')
    expect(editors.map((editor) => editor.textContent)).toEqual(['First', 'Second'])
  })

  it('moves a block down and writes the reordered markdown', () => {
    const onChange = vi.fn()
    renderWithProviders(<DraftPage jobId="job-1" page={1} markdown={'One\n\nTwo\n\nThree'} ariaLabel="Draft" onChange={onChange} />)
    fireEvent.click(screen.getAllByRole('button', { name: 'Move down' })[0])
    expect(onChange).toHaveBeenCalledWith('Two\n\nOne\n\nThree')
  })

  it('shows the page marker as a label with no move controls and keeps it first', () => {
    const onChange = vi.fn()
    renderWithProviders(<DraftPage jobId="job-1" page={1} markdown={'<!-- page 1 -->\n\nOne\n\nTwo'} ariaLabel="Draft" onChange={onChange} />)
    expect(screen.getByText('Page 1')).toBeTruthy()
    expect(screen.queryByText('<!-- page 1 -->')).toBeNull()
    expect(screen.getAllByRole('button', { name: 'Move down' })).toHaveLength(2)
    fireEvent.click(screen.getAllByRole('button', { name: 'Move down' })[0])
    expect(onChange).toHaveBeenCalledWith('<!-- page 1 -->\n\nTwo\n\nOne')
  })

  it('edits one formula block and keeps the others and the $$ delimiters', async () => {
    const onChange = vi.fn()
    renderWithProviders(<DraftPage jobId="job-1" page={1} markdown={'$$a = b$$\n\nKeep me'} ariaLabel="Draft" onChange={onChange} />)
    fireEvent.click(screen.getByRole('button', { name: /Edit formula/ }))
    fireEvent.change(await screen.findByLabelText('Formula (LaTeX)'), { target: { value: 'c = d' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(onChange).toHaveBeenCalledWith('$$c = d$$\n\nKeep me')
  })

  it('changes nothing when the formula editor is cancelled', async () => {
    const onChange = vi.fn()
    renderWithProviders(<DraftPage jobId="job-1" page={1} markdown={'$$a = b$$'} ariaLabel="Draft" onChange={onChange} />)
    fireEvent.click(screen.getByRole('button', { name: /Edit formula/ }))
    fireEvent.change(await screen.findByLabelText('Formula (LaTeX)'), { target: { value: 'c = d' } })
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(onChange).not.toHaveBeenCalled()
  })

  it('announces the new position after a move', () => {
    renderWithProviders(<DraftPage jobId="job-1" page={1} markdown={'One\n\nTwo'} ariaLabel="Draft" onChange={vi.fn()} />)
    fireEvent.click(screen.getAllByRole('button', { name: 'Move down' })[0])
    expect(screen.getByText('Moved block, position 2 of 2')).toBeTruthy()
  })
})

describe('DraftPage figure tray', () => {
  beforeEach(() => {
    Object.defineProperty(document, 'fonts', {
      value: { addEventListener: vi.fn(), removeEventListener: vi.fn() },
      configurable: true,
    })
    vi.mocked(getRemediationImage).mockResolvedValue('blob:figure')
  })

  it('adds a missing figure to the page from the tray', async () => {
    vi.mocked(getAltRecords).mockResolvedValue([{ page: 1, image_name: 'gone.png', alt_text: 'A missing figure' }])
    const onChange = vi.fn()
    renderWithProviders(<DraftPage jobId="job-1" page={1} markdown={'<!-- page 1 -->\n\nText'} ariaLabel="Draft" onChange={onChange} />)
    fireEvent.click(await screen.findByRole('button', { name: 'Add to page' }))
    expect(onChange).toHaveBeenCalledWith('<!-- page 1 -->\n\nText\n\n![A missing figure](images/gone.png)')
  })

  it('removing a figure returns it to the tray', async () => {
    vi.mocked(getAltRecords).mockResolvedValue([{ page: 1, image_name: 'p-1.png', alt_text: 'A plant' }])
    const onChange = vi.fn()
    renderWithProviders(<DraftPage jobId="job-1" page={1} markdown={'<!-- page 1 -->\n\n![A plant](images/p-1.png)'} ariaLabel="Draft" onChange={onChange} />)
    expect(screen.queryByRole('button', { name: 'Add to page' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Remove' }))
    expect(onChange).toHaveBeenCalledWith('<!-- page 1 -->')
    expect(await screen.findByRole('button', { name: 'Add to page' })).toBeTruthy()
  })
  it('deletes the chosen block and keeps the others in order', () => {
    const onChange = vi.fn()
    renderWithProviders(<DraftPage jobId="job-1" page={1} markdown={'<!-- page 1 -->\n\nOne\n\nTwo\n\nThree'} ariaLabel="Draft" onChange={onChange} />)
    fireEvent.click(screen.getAllByRole('button', { name: 'Delete block' })[1])
    expect(onChange).toHaveBeenCalledWith('<!-- page 1 -->\n\nOne\n\nThree')
    expect(screen.getAllByTestId('editor').map((editor) => editor.textContent)).toEqual(['One', 'Three'])
  })

  it('adds an empty text block at the end of the page', () => {
    const onChange = vi.fn()
    renderWithProviders(<DraftPage jobId="job-1" page={1} markdown={'<!-- page 1 -->\n\nOne'} ariaLabel="Draft" onChange={onChange} />)
    fireEvent.click(screen.getByRole('button', { name: 'Add text block' }))
    expect(onChange).toHaveBeenCalledWith('<!-- page 1 -->\n\nOne\n\n')
    expect(screen.getAllByTestId('editor').map((editor) => editor.textContent)).toEqual(['One', ''])
  })

  it('adds the new block after the block that was last focused', () => {
    renderWithProviders(<DraftPage jobId="job-1" page={1} markdown={'One\n\nTwo'} ariaLabel="Draft" onChange={vi.fn()} />)
    fireEvent.focus(screen.getAllByTestId('editor')[0])
    fireEvent.click(screen.getByRole('button', { name: 'Add text block' }))
    expect(screen.getAllByTestId('editor').map((editor) => editor.textContent)).toEqual(['One', '', 'Two'])
  })
})
