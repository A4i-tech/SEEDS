import { editorViewCtx } from '@milkdown/kit/core'
import { NodeSelection } from '@milkdown/kit/prose/state'
import { act, fireEvent, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { renderWithProviders } from '../../../test-utils/renderWithProviders'
import { MarkdownEditor } from '@features/review/components/MarkdownEditor'
import { getRemediationImage } from '@features/review/api/review'

vi.mock('@features/review/api/review', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@features/review/api/review')>()),
  getRemediationImage: vi.fn(),
}))

const crepes = vi.hoisted(() => [] as import('@milkdown/crepe').Crepe[])

vi.mock('@milkdown/crepe', async (importOriginal) => {
  const { Crepe } = await importOriginal<typeof import('@milkdown/crepe')>()
  return {
    Crepe: class extends Crepe {
      constructor(config: ConstructorParameters<typeof Crepe>[0]) {
        super(config)
        crepes.push(this)
        if (config?.defaultValue === 'boom') this.create = () => Promise.reject(new Error('boom'))
      }
    },
  }
})

const SOURCE = [
  'snake_case 2 * 3 [1] fill ____ a<b R&D &amp; costs $5 and $10',
  'தமிழ் பாடம் ಕನ್ನಡ ಪಾಠ',
  '| A | B |\n| --- | --- |\n| x \\| y | $x^2$ |',
  '![Leaf](images/a.jpg){alt="a \\"green\\" leaf"}',
  '$$\\frac{1}{2}$$',
  '<math display="block">\n<mi>x</mi>\n</math>\n\n<!-- spoken: x -->',
  'Area <math><mi>r</mi></math> of <image id="f1"/> here',
  '- \\(i) first\n- a\\) second',
].join('\n\n')

function render(value: string, onChange = vi.fn(), onReady = vi.fn()) {
  return renderWithProviders(
    <MarkdownEditor jobId="job-1" value={value} onChange={onChange} onReady={onReady} ariaLabel="Edit" />,
  )
}

async function open(value: string) {
  const onChange = vi.fn()
  const onReady = vi.fn()
  render(value, onChange, onReady)
  const editor = await screen.findByRole('textbox', { name: 'Edit' })
  await waitFor(() => expect(onReady).toHaveBeenCalled())
  const insert = (markdown: string) => act(() => onReady.mock.calls[0][0](markdown))
  const press = (key: string) => fireEvent.keyDown(editor, { key, altKey: true })
  return { editor, onChange, insert, press, saved: () => onChange.mock.calls.at(-1)?.[0] as string }
}

describe('MarkdownEditor', () => {
  beforeEach(() => {
    vi.mocked(getRemediationImage).mockResolvedValue(new Blob())
  })

  it('changes nothing until the reviewer edits, then only adds the new block at the end', async () => {
    const { insert, onChange, saved } = await open(SOURCE)
    expect(onChange).not.toHaveBeenCalled()
    insert('added')
    expect(saved()).toBe(`${SOURCE}\n\nadded`)
  })

  it('adds blocks in order after the cursor block once the editor had focus', async () => {
    const { editor, insert, saved } = await open('First\n\nLast')
    act(() => editor.focus())
    insert('one')
    insert('two')
    expect(saved()).toBe('First\n\none\n\ntwo\n\nLast')
  })

  it('shows the figure as a card and math and image markers as chips', async () => {
    await open(SOURCE)
    expect((await screen.findByLabelText<HTMLTextAreaElement>('Alt text')).value).toBe('a "green" leaf')
    expect(screen.getAllByText('Math')).toHaveLength(2)
    expect(screen.getByText('Figure')).toBeTruthy()
  })

  it.each([
    ['a table cell', '| A |\n| --- |\n| see ![](images/c.png){alt="A *b* c"} |'],
    ['the start of a list item', '- ![](images/c.png){alt="A *b* c"}'],
  ])('shows a figure in %s as an image and keeps its markdown', async (_, value) => {
    const { insert, saved } = await open(value)
    expect(await screen.findByRole('img', { name: 'A *b* c' })).toBeTruthy()
    insert('added')
    expect(saved()).toBe(`${value}\n\nadded`)
  })

  it.each([
    ['paragraph', 'One\n\nTwo', 'ZOne\n\nTwo'],
    ['table cell', '| A |\n| - |\n| b |', '| ZA |'],
  ])('saves an edit inside an existing %s', async (_, value, expected) => {
    const { editor, saved } = await open(value)
    fireEvent.paste(editor, { clipboardData: { getData: (type: string) => (type === 'text/plain' ? 'Z' : ''), files: [] } })
    expect(saved()).toContain(expected)
  })

  it('saves no <br /> for an empty line, which publishing would print as text', async () => {
    const { editor, onChange } = await open('Text')
    fireEvent.keyDown(editor, { key: 'Enter' })
    expect(onChange.mock.calls.flat().join()).not.toContain('<br')
  })

  it('leaves out blob images, which would be dead links once saved', async () => {
    const { editor, saved } = await open('Text')
    const html = '<p>Z<img src="blob:http://localhost/1" alt="preview"></p>'
    fireEvent.paste(editor, { clipboardData: { getData: (type: string) => (type === 'text/html' ? html : ''), files: [] } })
    expect(saved()).toContain('Z')
    expect(saved()).not.toContain('blob:')
  })

  it('saves figure edits as they are typed, without losing the field', async () => {
    const { saved } = await open('![](images/b.png){alt="Alt"}')
    const label = await screen.findByLabelText('Figure label')
    act(() => label.focus())
    fireEvent.change(label, { target: { value: 'Fig [1]' } })
    expect(saved()).toBe('![Fig \\[1\\]](images/b.png){alt="Alt"}')
    expect(screen.getByLabelText('Figure label')).toBe(label)
    expect(document.activeElement).toBe(label)
  })

  it('leaves text dragged within a figure field to the browser', async () => {
    await open('![](images/b.png){alt="Alt"}')
    expect(fireEvent.dragOver(await screen.findByLabelText('Alt text'))).toBe(true)
  })

  it('marks an empty alt text as an error', async () => {
    await open('![](images/b.png){alt="Alt"}')
    fireEvent.change(await screen.findByLabelText('Alt text'), { target: { value: ' ' } })
    expect(screen.getByText('Alt text is required')).toBeTruthy()
  })

  it('removes a figure from the markdown', async () => {
    const { saved } = await open('Text\n\n![](images/b.png){alt="Alt"}')
    fireEvent.click(await screen.findByRole('button', { name: 'Remove' }))
    expect(saved()).toBe('Text')
  })

  it('moves a block with Alt+arrow keys and keeps the cursor in it', async () => {
    const { press, saved } = await open('One\n\nTwo\n\nThree')
    press('ArrowDown')
    press('ArrowDown')
    expect(saved()).toBe('Two\n\nThree\n\nOne')
    press('ArrowUp')
    expect(saved()).toBe('Two\n\nOne\n\nThree')
  })

  it('moves a list item within its list and keeps the list-marker escapes', async () => {
    const { press, saved } = await open('- \\(i) first\n  - \\(a) nested\n- a\\) second\n- b\\. third')
    press('ArrowDown')
    expect(saved()).toBe('- a\\) second\n- \\(i) first\n  - \\(a) nested\n- b\\. third')
  })

  it.each([
    ['paragraph', 'Text', '(i) Read the text.', '\\(i) Read the text.'],
    ['quote', 'Text', '> a) Read the text.', '> a\\) Read the text.'],
    ['paragraph with a full stop', 'Text', 'b\\. Read the text.', 'b\\. Read the text.'],
  ])('keeps a list-like start of a %s as text', async (_, value, inserted, expected) => {
    const { insert, saved } = await open(value)
    insert(inserted)
    expect(saved()).toContain(expected)
  })

  it.each(['list_item', 'paragraph'])('moves only that item with Alt+arrows when its %s is selected', async (type) => {
    const { press, saved } = await open('- one\n- two\n\nText')
    crepes.at(-1)!.editor.action((ctx) => {
      const view = ctx.get(editorViewCtx)
      let pos = -1
      view.state.doc.descendants((node, at) => {
        if (pos < 0 && node.type.name === type) pos = at
      })
      view.dispatch(view.state.tr.setSelection(NodeSelection.create(view.state.doc, pos)))
    })
    press('ArrowDown')
    expect(saved()).toBe('- two\n- one\n\nText')
  })

  it('offers the allowed formats in every menu, with texts from the catalog', async () => {
    const { editor } = await open('')
    expect(editor.querySelector('[data-placeholder="Type here"]')).toBeTruthy()
    for (const name of ['Bold', 'Task list', 'Divider', 'Link', 'Table']) {
      expect((await screen.findAllByRole('button', { name })).length).toBeGreaterThan(0)
    }
    for (const name of ['Inline code', 'Inline math', 'Code block', 'Math block', 'Quote']) {
      expect(screen.queryByRole('button', { name })).toBeNull()
    }
  })

  it('inserts a new table from the toolbar', async () => {
    const { saved } = await open('Text')
    fireEvent.pointerDown(await screen.findByRole('button', { name: 'Table' }))
    expect(saved()).toContain('| :- |')
  })

  it('lets Tab leave the editor', async () => {
    const { editor } = await open('Text')
    expect(fireEvent.keyDown(editor, { key: 'Tab' })).toBe(true)
  })

  it('shows why the editor could not start', async () => {
    render('boom')
    expect(await screen.findByRole('alert')).toHaveTextContent('boom')
  })
})
