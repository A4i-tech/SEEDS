import { describe, expect, it } from 'vitest'

import { figureMarkdown, parseFigure, placedFigures } from '@features/review/utils/remediationFigures'

describe('parseFigure', () => {
  it('reads the alt text of a figure without a label', () => {
    expect(parseFigure('![](images/p-1.png){alt="A plant"}')).toEqual({ imageName: 'p-1.png', figure: { alt: 'A plant', label: '' } })
  })

  it('does not read the older figure forms', () => {
    expect(parseFigure('![A plant](images/p-1.png)')).toBeUndefined()
    expect(parseFigure('![A plant](images/p-1.png "A green plant")')).toBeUndefined()
  })

  it('reads the label and the alt text of a labelled figure', () => {
    expect(parseFigure('![Fig. 5.1: Use of handspan](images/p-1.png){alt="A hand on a table edge"}')).toEqual({
      imageName: 'p-1.png',
      figure: { alt: 'A hand on a table edge', label: 'Fig. 5.1: Use of handspan' },
    })
  })

  it('reads a quote inside the alt text of a labelled figure', () => {
    expect(parseFigure('![Fig. 1](images/p-1.png){alt="The word \\"scale\\" is printed"}')).toEqual({
      imageName: 'p-1.png',
      figure: { alt: 'The word "scale" is printed', label: 'Fig. 1' },
    })
  })

  it('reads an escaped backslash inside the alt text of a labelled figure', () => {
    expect(parseFigure('![Fig. 1](images/p-1.png){alt="The path C:\\\\dir ends with a backslash\\\\"}')).toEqual({
      imageName: 'p-1.png',
      figure: { alt: 'The path C:\\dir ends with a backslash\\', label: 'Fig. 1' },
    })
  })

  it('does not treat an image inside a paragraph as a figure', () => {
    expect(parseFigure('See ![x](images/a.png) here')).toBeUndefined()
    expect(parseFigure('![x](images/a.png) then text')).toBeUndefined()
  })

  it.each([
    '![Fig. 5.1: Use of handspan](images/p-1.png){alt="A hand on a table edge"}',
    '![Fig. 1](images/p-1.png){alt="The word \\"scale\\" is printed"}',
    '![Fig. 1](images/p-1.png){alt="The path C:\\\\dir ends with a backslash\\\\"}',
    '![Fig. 1](images/p-1.png){alt=""}',
    '![](images/p-1.png){alt="A plant"}',
  ])('writes the figure %s back unchanged', (line) => {
    const parsed = parseFigure(line)
    expect(figureMarkdown(parsed!.imageName, parsed!.figure)).toBe(line)
  })
})

describe('placedFigures', () => {
  it('lists the image names of the figures on the page', () => {
    const page = '<!-- page 2 -->\n\nIntro\n\n![](images/p-1.png){alt="A plant"}\n\nSee ![x](images/a.png) here\n\n![Fig. 2](images/p-2.png){alt="Other"}'
    expect(placedFigures(page)).toEqual(new Set(['p-1.png', 'p-2.png']))
  })
})

describe('figureMarkdown', () => {
  it('writes the label as the caption and the alt text as an attribute', () => {
    expect(figureMarkdown('p-1.png', { alt: 'A plant\nin a pot', label: ' Fig. 2 ' })).toBe(
      '![Fig. 2](images/p-1.png){alt="A plant in a pot"}',
    )
  })

  it('writes the alt text on one line with an empty label', () => {
    expect(figureMarkdown('p-1.png', { alt: ' A plant \n in a pot ', label: '' })).toBe('![](images/p-1.png){alt="A plant in a pot"}')
  })
})
