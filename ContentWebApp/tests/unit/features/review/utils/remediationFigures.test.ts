import { describe, expect, it } from 'vitest'

import { figureMarkdown, joinSegments, splitSegments } from '@features/review/utils/remediationFigures'

const page = '<!-- page 2 -->\n\nIntro\n\nMore text\n\n![Fig. 5.1: A plant](images/p-1.png){alt="A green plant"}\n\nMiddle\n\n![](images/p-2.png){alt="Other"}'

describe('splitSegments', () => {
  it('keeps figures as their own segments between text', () => {
    expect(splitSegments(page)).toEqual([
      { type: 'text', markdown: '<!-- page 2 -->\n\nIntro\n\nMore text' },
      { type: 'figure', imageName: 'p-1.png', figure: { alt: 'A green plant', label: 'Fig. 5.1: A plant' } },
      { type: 'text', markdown: 'Middle' },
      { type: 'figure', imageName: 'p-2.png', figure: { alt: 'Other', label: '' } },
    ])
  })

  it('does not treat an image inside a paragraph as a figure block', () => {
    expect(splitSegments('See ![x](images/a.png) here')).toEqual([{ type: 'text', markdown: 'See ![x](images/a.png) here' }])
  })

  it('does not read the older figure forms as figure blocks', () => {
    for (const line of ['![A plant](images/p-1.png)', '![A plant](images/p-1.png "A green plant")']) {
      expect(splitSegments(line)).toEqual([{ type: 'text', markdown: line }])
    }
  })

  it('reads quotes and backslashes in the alt text back as they were written', () => {
    expect(splitSegments('![Fig. 1](images/p-1.png){alt="a \\"b\\" c\\\\d"}')).toEqual([
      { type: 'figure', imageName: 'p-1.png', figure: { alt: 'a "b" c\\d', label: 'Fig. 1' } },
    ])
  })

  it('returns an empty text segment for an empty page', () => {
    expect(splitSegments('')).toEqual([{ type: 'text', markdown: '' }])
  })
})

describe('joinSegments', () => {
  it('round-trips a page', () => {
    expect(joinSegments(splitSegments(page))).toBe(page)
  })

  it('rewrites only the edited figure', () => {
    const segments = splitSegments(page)
    segments[1] = { type: 'figure', imageName: 'p-1.png', figure: { alt: 'A "fern"\nin a pot', label: 'Fig. 5.1: Fern' } }
    const next = joinSegments(segments)
    expect(next).toContain('![Fig. 5.1: Fern](images/p-1.png){alt="A \\"fern\\" in a pot"}')
    expect(next).toContain('![](images/p-2.png){alt="Other"}')
  })
})

describe('figureMarkdown', () => {
  it('writes an empty label when there is none, still with the alt text', () => {
    expect(figureMarkdown('p-1.png', { alt: 'A plant', label: ' ' })).toBe('![](images/p-1.png){alt="A plant"}')
  })
})

describe('table and display math blocks', () => {
  const table = '| A | B |\n| --- | --- |\n| 1 | 2 |'
  const math = '$$a = \\frac{v-u}{t}$$'

  it('leaves a pipe table inside the text segment for the editor', () => {
    const page = `Intro

${table}

Outro`
    expect(splitSegments(page)).toEqual([{ type: 'text', markdown: page }])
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
