import { fireEvent, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { renderWithProviders } from '../../../test-utils/renderWithProviders'
import { MarkdownEditor } from '@features/review/components/MarkdownEditor'

const SOURCE = '<!-- page 2 -->\n\nhello world AB > DE $x$\n\n![fig](images/a.jpg "t")'

describe('MarkdownEditor', () => {
  it('shows page, math and figure placeholders as chips and keeps them on edit', async () => {
    const onChange = vi.fn()
    renderWithProviders(<MarkdownEditor value={SOURCE} onChange={onChange} ariaLabel="Edit" />)
    expect(await screen.findByText('Page 2')).toBeTruthy()
    expect(screen.getByText('Math')).toBeTruthy()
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

  it('offers bold, italic, strikethrough, headings 1 to 3, bullet list and numbered list in the toolbar', async () => {
    renderWithProviders(<MarkdownEditor value="text" onChange={vi.fn()} ariaLabel="Edit" />)
    await screen.findByRole('button', { name: 'Italic' })
    expect(screen.getAllByRole('button').map((button) => button.getAttribute('aria-label'))).toEqual([
      'Bold',
      'Italic',
      'Strikethrough',
      'Heading 1',
      'Heading 2',
      'Heading 3',
      'Bullet list',
      'Numbered list',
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
  ])('writes %s as markdown', async (name, expected) => {
    const onChange = vi.fn()
    renderWithProviders(<MarkdownEditor value="item" onChange={onChange} ariaLabel="Edit" />)
    fireEvent.click(await screen.findByRole('button', { name }))
    await waitFor(() => expect(onChange).toHaveBeenCalledWith(expect.stringContaining(expected)))
  })

  it('shows headings, numbered items and struck text from the markdown', async () => {
    renderWithProviders(<MarkdownEditor value={'## Two\n\n1. first\n2. second\n\n~~gone~~'} ariaLabel="Edit" onChange={vi.fn()} />)
    expect((await screen.findByRole('heading', { level: 2 })).textContent).toBe('Two')
    expect(screen.getAllByRole('listitem').map((item) => item.textContent)).toEqual(['first', 'second'])
    expect(screen.getByText('gone').tagName).toBe('S')
  })
})
