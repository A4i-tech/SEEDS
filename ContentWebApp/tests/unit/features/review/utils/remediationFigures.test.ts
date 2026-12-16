import { describe, expect, it } from 'vitest'

import { figureMarkdown, joinSegments, splitSegments } from '@features/review/utils/remediationFigures'

const page = '<!-- page 2 -->\n\nIntro\n\nMore text\n\n![A plant](images/p-1.png)\n\nMiddle\n\n![Other](images/p-2.png)'

describe('splitSegments', () => {
  it('makes one segment for each block, with figures between the text', () => {
    expect(splitSegments(page)).toEqual([
      { type: 'text', markdown: '<!-- page 2 -->' },
      { type: 'text', markdown: 'Intro' },
      { type: 'text', markdown: 'More text' },
      { type: 'figure', imageName: 'p-1.png', figure: { alt: 'A plant', label: '' } },
      { type: 'text', markdown: 'Middle' },
      { type: 'figure', imageName: 'p-2.png', figure: { alt: 'Other', label: '' } },
    ])
  })

  it('reads the quoted title of an older draft as the alt text', () => {
    expect(splitSegments('![A plant](images/p-1.png "A green plant")')).toEqual([
      { type: 'figure', imageName: 'p-1.png', figure: { alt: 'A green plant', label: '' } },
    ])
  })

  it('reads the label and the alt text of a labelled figure', () => {
    expect(splitSegments('![Fig. 5.1: Use of handspan](images/p-1.png){alt="A hand on a table edge"}')).toEqual([
      { type: 'figure', imageName: 'p-1.png', figure: { alt: 'A hand on a table edge', label: 'Fig. 5.1: Use of handspan' } },
    ])
  })

  it('reads a quote inside the alt text of a labelled figure', () => {
    expect(splitSegments('![Fig. 1](images/p-1.png){alt="The word \\"scale\\" is printed"}')).toEqual([
      { type: 'figure', imageName: 'p-1.png', figure: { alt: 'The word "scale" is printed', label: 'Fig. 1' } },
    ])
  })

  it('reads an escaped backslash inside the alt text of a labelled figure', () => {
    expect(splitSegments('![Fig. 1](images/p-1.png){alt="The path C:\\\\dir ends with a backslash\\\\"}')).toEqual([
      { type: 'figure', imageName: 'p-1.png', figure: { alt: 'The path C:\\dir ends with a backslash\\', label: 'Fig. 1' } },
    ])
  })

  it('does not treat an image inside a paragraph as a figure block', () => {
    expect(splitSegments('See ![x](images/a.png) here')).toEqual([{ type: 'text', markdown: 'See ![x](images/a.png) here' }])
  })

  it('returns an empty text segment for an empty page', () => {
    expect(splitSegments('')).toEqual([{ type: 'text', markdown: '' }])
  })
})

describe('joinSegments', () => {
  it('round-trips a page', () => {
    expect(joinSegments(splitSegments(page))).toBe(page)
  })

  it.each([
    '![Fig. 5.1: Use of handspan](images/p-1.png){alt="A hand on a table edge"}',
    '![Fig. 1](images/p-1.png){alt="The word \\"scale\\" is printed"}',
    '![Fig. 1](images/p-1.png){alt="The path C:\\\\dir ends with a backslash\\\\"}',
    '![Fig. 1](images/p-1.png){alt=""}',
    '![A plant](images/p-1.png)',
  ])('round-trips the figure %s', (figure) => {
    expect(joinSegments(splitSegments(figure))).toBe(figure)
  })

  it('rewrites only the edited figure', () => {
    const segments = splitSegments(page)
    segments[1] = { type: 'figure', imageName: 'p-1.png', figure: { alt: 'A fern\nin a pot', label: '' } }
    const next = joinSegments(segments)
    expect(next).toContain('![A fern in a pot](images/p-1.png)')
    expect(next).toContain('![Other](images/p-2.png)')
  })
})

describe('figureMarkdown', () => {
  it('writes the label as the caption and the alt text as an attribute', () => {
    expect(figureMarkdown('p-1.png', { alt: 'A plant\nin a pot', label: ' Fig. 2 ' })).toBe(
      '![Fig. 2](images/p-1.png){alt="A plant in a pot"}',
    )
  })

  it('writes the alt text on one line and no title', () => {
    expect(figureMarkdown('p-1.png', { alt: ' A plant \n in a pot ', label: '' })).toBe('![A plant in a pot](images/p-1.png)')
  })
})

describe('table and display math blocks', () => {
  const table = '| A | B |\n| --- | --- |\n| 1 | 2 |'
  const math = '$$a = \\frac{v-u}{t}$$'

  it('keeps a pipe table as one text segment for the editor', () => {
    const page = `Intro

${table}

Outro`
    expect(splitSegments(page)).toEqual([
      { type: 'text', markdown: 'Intro' },
      { type: 'text', markdown: table },
      { type: 'text', markdown: 'Outro' },
    ])
  })

  it('keeps display math as its own raw segment, including multi-line math', () => {
    expect(splitSegments(math)).toEqual([{ type: 'raw', markdown: math }])
    const multi = '$$\na = b\n$$'
    expect(splitSegments(multi)).toEqual([{ type: 'raw', markdown: multi }])
  })

  it('does not treat a paragraph with a pipe or a dollar as raw', () => {
    expect(splitSegments('cost is $5 | or $6')).toEqual([{ type: 'text', markdown: 'cost is $5 | or $6' }])
  })
})
