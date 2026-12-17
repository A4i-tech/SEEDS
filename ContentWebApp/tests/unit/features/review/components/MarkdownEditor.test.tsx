import { act, fireEvent, screen, waitFor } from '@testing-library/react'
import { createRef } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { renderWithProviders } from '../../../test-utils/renderWithProviders'
import { MarkdownEditor, type MarkdownEditorHandle } from '@features/review/components/MarkdownEditor'
import { getRemediationImage } from '@features/review/api/review'

vi.mock('@features/review/api/review', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@features/review/api/review')>()),
  getRemediationImage: vi.fn(),
}))

const SOURCE = '<!-- page 2 -->\n\nhello world AB > DE $x$\n\n![](images/a.jpg){alt="t"}'

describe('MarkdownEditor', () => {
  beforeEach(() => {
    vi.mocked(getRemediationImage).mockResolvedValue('blob:figure')
    Object.defineProperty(document, 'fonts', {
      value: { addEventListener: vi.fn(), removeEventListener: vi.fn() },
      configurable: true,
    })
  })


  it('shows a formula in a chip drawn with KaTeX, not as a Math label', async () => {
    const { container } = renderWithProviders(
      <MarkdownEditor jobId="job-1" value={'a $60^\\circ$ and $30^\\circ$'} onChange={vi.fn()} ariaLabel="Edit" />,
    )
    await waitFor(() => expect(container.querySelectorAll('[data-raw] .katex').length).toBe(2))
    expect(screen.queryByText('Math')).toBeNull()
    expect(container.querySelector('[data-raw] annotation')?.textContent).toBe('60^\\circ')
  })

  it('opens the formula editor from a chip and saves the change into the markdown', async () => {
    const onChange = vi.fn()
    renderWithProviders(<MarkdownEditor jobId="job-1" value={'angle $60^\\circ$ here'} onChange={onChange} ariaLabel="Edit" />)
    fireEvent.click(await screen.findByRole('button', { name: /Edit formula/ }))
    const field = (await screen.findByLabelText('Formula (LaTeX)')) as HTMLTextAreaElement
    expect(field.value).toBe('60^\\circ')
    fireEvent.change(field, { target: { value: '45^\\circ' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(onChange).toHaveBeenCalled())
    expect(onChange.mock.calls.at(-1)?.[0]).toContain('$45^\\circ$')
    expect(onChange.mock.calls.at(-1)?.[0]).not.toContain('60')
  })

  it('changes nothing when the formula editor is cancelled', async () => {
    const onChange = vi.fn()
    renderWithProviders(<MarkdownEditor jobId="job-1" value={'a $x$ b'} onChange={onChange} ariaLabel="Edit" />)
    fireEvent.click(await screen.findByRole('button', { name: /Edit formula/ }))
    fireEvent.change(await screen.findByLabelText('Formula (LaTeX)'), { target: { value: 'y' } })
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(onChange).not.toHaveBeenCalled()
  })

  it('shows a formula that KaTeX cannot parse without crashing', async () => {
    renderWithProviders(<MarkdownEditor jobId="job-1" value={'a $\\frac{1$ b'} onChange={vi.fn()} ariaLabel="Edit" />)
    fireEvent.click(await screen.findByRole('button', { name: /Edit formula/ }))
    expect(await screen.findByLabelText('Formula (LaTeX)')).toBeTruthy()
  })

  it('keeps the Math label for MathML, which has no LaTeX to draw', async () => {
    renderWithProviders(<MarkdownEditor jobId="job-1" value={'a <math><mi>x</mi></math> b'} onChange={vi.fn()} ariaLabel="Edit" />)
    expect(await screen.findByText('Math')).toBeTruthy()
  })

  it('shows page and figure placeholders as chips and keeps them and the formula on edit', async () => {
    const onChange = vi.fn()
    renderWithProviders(<MarkdownEditor jobId="job-1" value={SOURCE} onChange={onChange} ariaLabel="Edit" />)
    expect(await screen.findByText('Page 2')).toBeTruthy()
    expect(screen.getByLabelText('Alt text')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Bold' }))
    fireEvent.click(screen.getByRole('button', { name: 'Heading 1' }))
    await waitFor(() => expect(onChange).toHaveBeenCalled())
    const saved = onChange.mock.calls.at(-1)?.[0] as string
    expect(saved).toContain('<!-- page 2 -->')
    expect(saved).toContain('$x$')
    expect(saved).toContain('![](images/a.jpg){alt="t"}')
    expect(saved).toContain('AB > DE')
  })

  it('shows the common buttons and keeps the rest in a More menu', async () => {
    renderWithProviders(<MarkdownEditor jobId="job-1" value="text" onChange={vi.fn()} ariaLabel="Edit" />)
    await screen.findByRole('button', { name: 'Italic' })
    expect(screen.getAllByRole('button').map((button) => button.getAttribute('aria-label'))).toEqual([
      'Bold',
      'Italic',
      'Strikethrough',
      'Code',
      'Link',
      'Normal text',
      'Heading 1',
      'Heading 2',
      'Heading 3',
      'Bullet list',
      'Numbered list',
      'Insert table',
      'More',
    ])
    fireEvent.click(screen.getByRole('button', { name: 'More' }))
    expect((await screen.findAllByRole('menuitem')).map((item) => item.textContent)).toEqual([
      'Heading 4',
      'Heading 5',
      'Heading 6',
      'Indent list item',
      'Outdent list item',
      'Quote',
      'Code block',
      'Divider',
      'Line break',
      'Unlink',
    ])
  })

  it('shows bold text and bullet items from the markdown as formatted text', async () => {
    renderWithProviders(<MarkdownEditor jobId="job-1" value={'a **bold** word\n\n- one\n- two'} ariaLabel="Edit" onChange={vi.fn()} />)
    expect((await screen.findByText('bold')).tagName).toBe('STRONG')
    expect(screen.getAllByRole('listitem').map((item) => item.textContent)).toEqual(['one', 'two'])
  })

  it('turns the text into a bullet list from the toolbar', async () => {
    const onChange = vi.fn()
    renderWithProviders(<MarkdownEditor jobId="job-1" value="item" onChange={onChange} ariaLabel="Edit" />)
    fireEvent.click(await screen.findByRole('button', { name: 'Bullet list' }))
    await waitFor(() => expect(onChange).toHaveBeenCalledWith(expect.stringContaining('- item')))
  })

  it.each([
    ['Heading 2', '## item'],
    ['Heading 3', '### item'],
    ['Numbered list', '1. item'],
  ])('writes %s as markdown from the toolbar', async (name, expected) => {
    const onChange = vi.fn()
    renderWithProviders(<MarkdownEditor jobId="job-1" value="item" onChange={onChange} ariaLabel="Edit" />)
    fireEvent.click(await screen.findByRole('button', { name }))
    await waitFor(() => expect(onChange).toHaveBeenCalledWith(expect.stringContaining(expected)))
  })

  it.each([
    ['Heading 4', '#### item'],
    ['Heading 5', '##### item'],
    ['Heading 6', '###### item'],
    ['Quote', '> item'],
    ['Code block', '```'],
    ['Divider', '---'],
  ])('writes %s as markdown from the More menu', async (name, expected) => {
    const onChange = vi.fn()
    renderWithProviders(<MarkdownEditor jobId="job-1" value="item" onChange={onChange} ariaLabel="Edit" />)
    fireEvent.click(await screen.findByRole('button', { name: 'More' }))
    fireEvent.click(await screen.findByRole('menuitem', { name }))
    await waitFor(() => expect(onChange).toHaveBeenCalledWith(expect.stringContaining(expected)))
  })

  it('turns a heading back into normal text', async () => {
    const onChange = vi.fn()
    renderWithProviders(<MarkdownEditor jobId="job-1" value="## item" onChange={onChange} ariaLabel="Edit" />)
    fireEvent.click(await screen.findByRole('button', { name: 'Normal text' }))
    await waitFor(() => expect(onChange.mock.calls.at(-1)?.[0]).not.toContain('#'))
  })

  it('inserts a line break', async () => {
    const onChange = vi.fn()
    renderWithProviders(<MarkdownEditor jobId="job-1" value="item" onChange={onChange} ariaLabel="Edit" />)
    fireEvent.click(await screen.findByRole('button', { name: 'More' }))
    fireEvent.click(await screen.findByRole('menuitem', { name: 'Line break' }))
    await waitFor(() => expect(onChange).toHaveBeenCalled())
  })

  it('inserts a table and shows row and column buttons only inside it', async () => {
    const onChange = vi.fn()
    renderWithProviders(<MarkdownEditor jobId="job-1" value="item" onChange={onChange} ariaLabel="Edit" />)
    expect(screen.queryByRole('button', { name: 'Add row below' })).toBeNull()
    fireEvent.click(await screen.findByRole('button', { name: 'Insert table' }))
    await waitFor(() => expect(onChange.mock.calls.at(-1)?.[0]).toContain('| --- | --- | --- |'))
    expect(await screen.findByRole('button', { name: 'Add row below' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Delete table' })).toBeTruthy()
    const rows = (markdown: string) => markdown.trim().split('\n').length
    const before = rows(onChange.mock.calls.at(-1)?.[0] as string)
    fireEvent.click(screen.getByRole('button', { name: 'Add row below' }))
    await waitFor(() => expect(rows(onChange.mock.calls.at(-1)?.[0] as string)).toBe(before + 1))
  })

  it('shows a link and a quote from the markdown and keeps the link on edit', async () => {
    const onChange = vi.fn()
    renderWithProviders(<MarkdownEditor jobId="job-1" value={'[site](https://example.com)\n\n> quoted'} onChange={onChange} ariaLabel="Edit" />)
    expect((await screen.findByText('site')).closest('a')?.getAttribute('href')).toBe('https://example.com')
    expect(screen.getByText('quoted').closest('blockquote')).toBeTruthy()
  })

  it('shows headings, numbered items and struck text from the markdown', async () => {
    renderWithProviders(<MarkdownEditor jobId="job-1" value={'## Two\n\n1. first\n2. second\n\n~~gone~~'} ariaLabel="Edit" onChange={vi.fn()} />)
    expect((await screen.findByRole('heading', { level: 2 })).textContent).toBe('Two')
    expect(screen.getAllByRole('listitem').map((item) => item.textContent)).toEqual(['first', 'second'])
    expect(screen.getByText('gone').tagName).toBe('S')
  })
  it('shows a page of several blocks as one editor with one toolbar', async () => {
    const { container } = renderWithProviders(<MarkdownEditor jobId="job-1" value={'Intro\n\n## Two\n\nOutro'} ariaLabel="Edit" onChange={vi.fn()} />)
    expect(await screen.findByRole('heading', { level: 2 })).toBeTruthy()
    expect(container.querySelectorAll('[aria-label="Edit"]')).toHaveLength(1)
    expect(screen.getAllByRole('button', { name: 'Bold' })).toHaveLength(1)
    expect(screen.queryByRole('button', { name: 'Move down' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Delete block' })).toBeNull()
  })

  it('writes an edited figure alt text back into the page markdown', async () => {
    const onChange = vi.fn()
    renderWithProviders(<MarkdownEditor jobId="job-1" value={'Intro\n\n![](images/p-1.png){alt="A plant"}\n\nOutro'} onChange={onChange} ariaLabel="Edit" />)
    const alt = await screen.findByLabelText('Alt text')
    fireEvent.change(alt, { target: { value: 'A fern' } })
    fireEvent.blur(alt)
    await waitFor(() => expect(onChange).toHaveBeenCalledWith('Intro\n\n![](images/p-1.png){alt="A fern"}\n\nOutro'))
  })

  it('keeps a paragraph that starts with an image as a paragraph', async () => {
    const onChange = vi.fn()
    renderWithProviders(<MarkdownEditor jobId="job-1" value={'![a](images/x.png) then text\n\nOutro'} onChange={onChange} ariaLabel="Edit" />)
    fireEvent.click(await screen.findByRole('button', { name: 'Heading 1' }))
    await waitFor(() => expect(onChange).toHaveBeenCalled())
    expect(onChange.mock.calls.at(-1)?.[0]).toBe('# ![a](images/x.png) then text\n\nOutro')
  })

  it('draws display math and saves an edited formula with its $$ delimiters', async () => {
    const onChange = vi.fn()
    const { container } = renderWithProviders(<MarkdownEditor jobId="job-1" value={'$$a = b$$\n\nKeep me'} onChange={onChange} ariaLabel="Edit" />)
    await waitFor(() => expect(container.querySelector('.katex-display')).toBeTruthy())
    fireEvent.click(screen.getByRole('button', { name: /Edit formula/ }))
    fireEvent.change(await screen.findByLabelText('Formula (LaTeX)'), { target: { value: 'c = d' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(onChange).toHaveBeenCalledWith('$$c = d$$\n\nKeep me'))
  })

  it('keeps a display formula that spans lines', async () => {
    const onChange = vi.fn()
    const ref = createRef<MarkdownEditorHandle>()
    const { container } = renderWithProviders(<MarkdownEditor ref={ref} jobId="job-1" value={'$$\na = b\n$$\n\nKeep me'} onChange={onChange} ariaLabel="Edit" />)
    await waitFor(() => expect(container.querySelector('.katex-display')).toBeTruthy())
    act(() => ref.current?.insertText('Added'))
    await waitFor(() => expect(onChange).toHaveBeenLastCalledWith('$$\na = b\n$$\n\nAdded\n\nKeep me'))
  })

  it('opens a page that holds only the page marker and keeps it first on edit', async () => {
    const onChange = vi.fn()
    const ref = createRef<MarkdownEditorHandle>()
    renderWithProviders(<MarkdownEditor ref={ref} jobId="job-1" value="<!-- page 1 -->" onChange={onChange} ariaLabel="Edit" />)
    expect(await screen.findByText('Page 1')).toBeTruthy()
    act(() => ref.current?.insertText('Added'))
    await waitFor(() => expect(onChange).toHaveBeenLastCalledWith('<!-- page 1 -->\n\nAdded'))
  })

  it('adds markdown after the block that holds the cursor', async () => {
    const onChange = vi.fn()
    const ref = createRef<MarkdownEditorHandle>()
    renderWithProviders(<MarkdownEditor ref={ref} jobId="job-1" value={'One\n\nTwo'} onChange={onChange} ariaLabel="Edit" />)
    await screen.findByText('One')
    act(() => ref.current?.insertText('Added with $x$'))
    await waitFor(() => expect(onChange).toHaveBeenLastCalledWith('One\n\nAdded with $x$\n\nTwo'))
  })

  it('adds a figure after the block that holds the cursor', async () => {
    const onChange = vi.fn()
    const ref = createRef<MarkdownEditorHandle>()
    renderWithProviders(<MarkdownEditor ref={ref} jobId="job-1" value={'One\n\nTwo'} onChange={onChange} ariaLabel="Edit" />)
    await screen.findByText('One')
    act(() => ref.current?.insertFigure('gone.png', 'A missing figure'))
    await waitFor(() => expect(onChange).toHaveBeenLastCalledWith('One\n\n![](images/gone.png){alt="A missing figure"}\n\nTwo'))
  })

  it('gives each block a drag handle', async () => {
    renderWithProviders(<MarkdownEditor jobId="job-1" value={'One\n\nTwo'} onChange={vi.fn()} ariaLabel="Edit" />)
    expect(await screen.findByLabelText('Drag block')).toBeTruthy()
  })
})
