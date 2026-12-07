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

  it('keeps the heading tag and exposes it one level lower to assistive tech', async () => {
    const { container } = renderWithProviders(<MarkdownEditor value={'# Title\n\n## Sub'} onChange={vi.fn()} ariaLabel="Edit" />)
    await screen.findByText('Title')
    expect(container.querySelector('h1')).toHaveAttribute('aria-level', '2')
    expect(container.querySelector('h2')).toHaveAttribute('aria-level', '3')
  })

  it('offers exactly bold, italic and heading 1 in the toolbar', async () => {
    renderWithProviders(<MarkdownEditor value="text" onChange={vi.fn()} ariaLabel="Edit" />)
    await screen.findByRole('button', { name: 'Italic' })
    expect(screen.getAllByRole('button').map((button) => button.getAttribute('aria-label'))).toEqual(['Bold', 'Italic', 'Heading 1'])
  })
})
