import { act, fireEvent, screen, waitFor } from '@testing-library/react'
import { createRef } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { renderWithProviders } from '../../../test-utils/renderWithProviders'
import { MarkdownEditor } from '@features/review/components/MarkdownEditor'
import { getRemediationImage } from '@features/review/api/review'

vi.mock('@features/review/api/review', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@features/review/api/review')>()),
  getRemediationImage: vi.fn(),
}))

URL.createObjectURL = vi.fn(() => 'blob:figure')
URL.revokeObjectURL = vi.fn()

const SOURCE = [
  '<!-- page 2 -->',
  'snake_case 2 * 3 [1] fill ____ a<b R&D &amp; costs $5 and $10',
  '| A | B |\n| --- | --- |\n| x \\| y | $x^2$ |',
  '![Leaf](images/a.jpg){alt="a \\"green\\" leaf"}',
  '$$\\frac{1}{2}$$',
].join('\n\n')

async function open(value: string) {
  const onChange = vi.fn()
  const ref = createRef<(markdown: string) => void>()
  const view = renderWithProviders(
    <MarkdownEditor ref={ref} jobId="job-1" value={value} onChange={onChange} ariaLabel="Edit" />,
  )
  await screen.findByRole('textbox', { name: 'Edit' })
  return { ...view, onChange, insert: ref, saved: () => onChange.mock.calls.at(-1)?.[0] as string }
}

describe('MarkdownEditor', () => {
  beforeEach(() => {
    Object.defineProperty(document, 'fonts', {
      value: { addEventListener: vi.fn(), removeEventListener: vi.fn() },
      configurable: true,
    })
    vi.mocked(getRemediationImage).mockResolvedValue(new Blob())
  })

  it('keeps every other block byte for byte when text is added', async () => {
    const { insert, saved } = await open(SOURCE)
    act(() => insert.current!('added'))
    expect(saved()).toBe(SOURCE.replace('-->\n\n', '-->\n\nadded\n\n'))
  })

  it('shows the page marker as a chip and the figure as a card', async () => {
    await open(SOURCE)
    expect(screen.getByText('Page 2')).toBeTruthy()
    expect((await screen.findByLabelText<HTMLTextAreaElement>('Alt text')).value).toBe('a "green" leaf')
  })

  it('does not hide text that shares a line with the page marker', async () => {
    await open('<!-- page 2 --> typed')
    expect(screen.getByText('<!-- page 2 --> typed')).toBeTruthy()
  })

  it('writes an edited figure alt text back into the markdown', async () => {
    const { saved } = await open(SOURCE)
    const field = await screen.findByLabelText('Alt text')
    fireEvent.change(field, { target: { value: 'new' } })
    fireEvent.blur(field)
    await waitFor(() => expect(saved()).toBe(SOURCE.replace('a \\"green\\" leaf', 'new')))
  })

  it('adds a figure after the block that holds the cursor', async () => {
    const { insert, saved } = await open('<!-- page 1 -->\n\nText')
    act(() => insert.current!('![](images/b.png){alt="Alt"}'))
    expect(saved()).toBe('<!-- page 1 -->\n\n![](images/b.png){alt="Alt"}\n\nText')
  })

  it('removes a figure from the markdown', async () => {
    const { saved } = await open('<!-- page 1 -->\n\n![](images/b.png){alt="Alt"}')
    fireEvent.click(await screen.findByRole('button', { name: 'Remove' }))
    expect(saved()).toBe('<!-- page 1 -->')
  })
})
