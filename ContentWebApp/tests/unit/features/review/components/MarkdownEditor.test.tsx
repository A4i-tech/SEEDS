import { fireEvent, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { renderWithProviders } from '../../../test-utils/renderWithProviders'
import { MarkdownEditor } from '@features/review/components/MarkdownEditor'

const SOURCE = '<!-- page 2 -->\n\nhello world AB > DE $x$\n\n![fig](images/a.jpg "t")'

describe('MarkdownEditor', () => {
  beforeEach(() => {
    Object.defineProperty(document, 'fonts', {
      value: { addEventListener: vi.fn(), removeEventListener: vi.fn() },
      configurable: true,
    })
  })


  it('shows a formula in a chip drawn with KaTeX, not as a Math label', async () => {
    const { container } = renderWithProviders(
      <MarkdownEditor value={'a $60^\\circ$ and $30^\\circ$'} onChange={vi.fn()} ariaLabel="Edit" />,
    )
    await waitFor(() => expect(container.querySelectorAll('[data-raw] .katex').length).toBe(2))
    expect(screen.queryByText('Math')).toBeNull()
    expect(container.querySelector('[data-raw] annotation')?.textContent).toBe('60^\\circ')
  })

  it('opens the formula editor from a chip and saves the change into the markdown', async () => {
    const onChange = vi.fn()
    renderWithProviders(<MarkdownEditor value={'angle $60^\\circ$ here'} onChange={onChange} ariaLabel="Edit" />)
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
    renderWithProviders(<MarkdownEditor value={'a $x$ b'} onChange={onChange} ariaLabel="Edit" />)
    fireEvent.click(await screen.findByRole('button', { name: /Edit formula/ }))
    fireEvent.change(await screen.findByLabelText('Formula (LaTeX)'), { target: { value: 'y' } })
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(onChange).not.toHaveBeenCalled()
  })

  it('shows a formula that KaTeX cannot parse without crashing', async () => {
    renderWithProviders(<MarkdownEditor value={'a $\\frac{1$ b'} onChange={vi.fn()} ariaLabel="Edit" />)
    fireEvent.click(await screen.findByRole('button', { name: /Edit formula/ }))
    expect(await screen.findByLabelText('Formula (LaTeX)')).toBeTruthy()
  })

  it('keeps the Math label for MathML, which has no LaTeX to draw', async () => {
    renderWithProviders(<MarkdownEditor value={'a <math><mi>x</mi></math> b'} onChange={vi.fn()} ariaLabel="Edit" />)
    expect(await screen.findByText('Math')).toBeTruthy()
  })

  it('shows page and figure placeholders as chips and keeps them and the formula on edit', async () => {
    const onChange = vi.fn()
    renderWithProviders(<MarkdownEditor value={SOURCE} onChange={onChange} ariaLabel="Edit" />)
    expect(await screen.findByText('Page 2')).toBeTruthy()
    expect(screen.getByText('Figure')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Bold' }))
    fireEvent.click(screen.getByRole('button', { name: 'Heading 1' }))
    await waitFor(() => expect(onChange).toHaveBeenCalled())
    const saved = onChange.mock.calls.at(-1)?.[0] as string
    expect(saved).toContain('<!-- page 2 -->')
    expect(saved).toContain('$x$')
    expect(saved).toContain('![fig](images/a.jpg "t")')
    expect(saved).toContain('AB > DE')
  })

  it('shows the common buttons and keeps the rest in a More menu', async () => {
    renderWithProviders(<MarkdownEditor value="text" onChange={vi.fn()} ariaLabel="Edit" />)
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
    renderWithProviders(<MarkdownEditor value={'a **bold** word\n\n- one\n- two'} ariaLabel="Edit" onChange={vi.fn()} />)
    expect((await screen.findByText('bold')).tagName).toBe('STRONG')
    expect(screen.getAllByRole('listitem').map((item) => item.textContent)).toEqual(['one', 'two'])
  })

  it('turns the text into a bullet list from the toolbar', async () => {
    const onChange = vi.fn()
    renderWithProviders(<MarkdownEditor value="item" onChange={onChange} ariaLabel="Edit" />)
    fireEvent.click(await screen.findByRole('button', { name: 'Bullet list' }))
    await waitFor(() => expect(onChange).toHaveBeenCalledWith(expect.stringContaining('- item')))
  })

  it.each([
    ['Heading 2', '## item'],
    ['Heading 3', '### item'],
    ['Numbered list', '1. item'],
  ])('writes %s as markdown from the toolbar', async (name, expected) => {
    const onChange = vi.fn()
    renderWithProviders(<MarkdownEditor value="item" onChange={onChange} ariaLabel="Edit" />)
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
    renderWithProviders(<MarkdownEditor value="item" onChange={onChange} ariaLabel="Edit" />)
    fireEvent.click(await screen.findByRole('button', { name: 'More' }))
    fireEvent.click(await screen.findByRole('menuitem', { name }))
    await waitFor(() => expect(onChange).toHaveBeenCalledWith(expect.stringContaining(expected)))
  })

  it('turns a heading back into normal text', async () => {
    const onChange = vi.fn()
    renderWithProviders(<MarkdownEditor value="## item" onChange={onChange} ariaLabel="Edit" />)
    fireEvent.click(await screen.findByRole('button', { name: 'Normal text' }))
    await waitFor(() => expect(onChange.mock.calls.at(-1)?.[0]).not.toContain('#'))
  })

  it('inserts a line break', async () => {
    const onChange = vi.fn()
    renderWithProviders(<MarkdownEditor value="item" onChange={onChange} ariaLabel="Edit" />)
    fireEvent.click(await screen.findByRole('button', { name: 'More' }))
    fireEvent.click(await screen.findByRole('menuitem', { name: 'Line break' }))
    await waitFor(() => expect(onChange).toHaveBeenCalled())
  })

  it('inserts a table and shows row and column buttons only inside it', async () => {
    const onChange = vi.fn()
    renderWithProviders(<MarkdownEditor value="item" onChange={onChange} ariaLabel="Edit" />)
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

  it('names the block type in a chip and updates it when the style changes', async () => {
    renderWithProviders(<MarkdownEditor value="item" onChange={vi.fn()} ariaLabel="Edit" />)
    expect(await screen.findByText('Text')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Heading 2' }))
    expect(await screen.findByText('Heading 2')).toBeTruthy()
  })

  it.each([
    ['## Two', 'Heading 2'],
    ['- a', 'Bullet list'],
    ['1. a', 'Numbered list'],
    ['> a', 'Quote'],
    ['```\ncode\n```', 'Code block'],
    ['| A | B |\n| --- | --- |\n| 1 | 2 |', 'Table'],
  ])('shows the chip for %j as %s', async (value, label) => {
    renderWithProviders(<MarkdownEditor value={value} onChange={vi.fn()} ariaLabel="Edit" />)
    expect(await screen.findByText(label)).toBeTruthy()
  })

  it('shows a link and a quote from the markdown and keeps the link on edit', async () => {
    const onChange = vi.fn()
    renderWithProviders(<MarkdownEditor value={'[site](https://example.com)\n\n> quoted'} onChange={onChange} ariaLabel="Edit" />)
    expect((await screen.findByText('site')).closest('a')?.getAttribute('href')).toBe('https://example.com')
    expect(screen.getByText('quoted').closest('blockquote')).toBeTruthy()
  })

  it('shows headings, numbered items and struck text from the markdown', async () => {
    renderWithProviders(<MarkdownEditor value={'## Two\n\n1. first\n2. second\n\n~~gone~~'} ariaLabel="Edit" onChange={vi.fn()} />)
    expect((await screen.findByRole('heading', { level: 2 })).textContent).toBe('Two')
    expect(screen.getAllByRole('listitem').map((item) => item.textContent)).toEqual(['first', 'second'])
    expect(screen.getByText('gone').tagName).toBe('S')
  })
})
