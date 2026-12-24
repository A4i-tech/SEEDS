import { describe, expect, it } from 'vitest'

import { figureMarkdown, maskInline, parseFigure, unmaskInline, usesImage } from '@features/review/utils/remediationFigures'

describe('parseFigure', () => {
  it('reads the alt text of a figure without a label', () => {
    expect(parseFigure('![](images/p-1.png){alt="A plant"}')).toEqual({ imageName: 'p-1.png', alt: 'A plant', label: '' })
  })

  it('does not read the older figure forms', () => {
    expect(parseFigure('![A plant](images/p-1.png)')).toBeUndefined()
    expect(parseFigure('![A plant](images/p-1.png "A green plant")')).toBeUndefined()
  })

  it('reads the label and the alt text of a labelled figure', () => {
    expect(parseFigure('![Fig. 5.1: Use of handspan](images/p-1.png){alt="A hand on a table edge"}')).toEqual({
      imageName: 'p-1.png',
      alt: 'A hand on a table edge',
      label: 'Fig. 5.1: Use of handspan',
    })
  })

  it('reads a quote inside the alt text of a labelled figure', () => {
    expect(parseFigure('![Fig. 1](images/p-1.png){alt="The word \\"scale\\" is printed"}')).toEqual({
      imageName: 'p-1.png',
      alt: 'The word "scale" is printed',
      label: 'Fig. 1',
    })
  })

  it('reads an escaped backslash inside the alt text of a labelled figure', () => {
    expect(parseFigure('![Fig. 1](images/p-1.png){alt="The path C:\\\\dir ends with a backslash\\\\"}')).toEqual({
      imageName: 'p-1.png',
      alt: 'The path C:\\dir ends with a backslash\\',
      label: 'Fig. 1',
    })
  })

  it('reads brackets in a label, escaped or not', () => {
    expect(parseFigure('![Fig \\[1\\]](images/a.png){alt="A"}')?.label).toBe('Fig [1]')
    expect(parseFigure('![Fig [1]](images/a.png){alt="A"}')?.label).toBe('Fig [1]')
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
    expect(figureMarkdown(parsed!.imageName, parsed!)).toBe(line)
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

  it.each(['ends in \\', 'a \\] b', 'two \\\\', '$\\frac{1}{2}$'])('reads back the label %s as written', (label) => {
    expect(parseFigure(figureMarkdown('a.jpg', { alt: 'x', label }))?.label).toBe(label)
  })

  it('escapes brackets in the label', () => {
    expect(figureMarkdown('a.png', { alt: 'A', label: 'Fig [1]' })).toBe('![Fig \\[1\\]](images/a.png){alt="A"}')
  })
})

describe('maskInline', () => {
  const FIGURE = '![](images/a.png){alt="x * y | z"}'

  it('leaves a figure that is a block of its own', () => {
    const markdown = `One\n\n${FIGURE}\n\nTwo`
    expect(maskInline(markdown)).toBe(markdown)
    expect(maskInline(FIGURE)).toBe(FIGURE)
  })

  it.each([
    `| A |\n| --- |\n| ${FIGURE} |`,
    `- ${FIGURE}`,
    `See ${FIGURE} here`,
    'Area <math><mi>r</mi></math> here',
    '<math display="block">\n<mi>x</mi>\n</math>\n\n<!-- spoken: x -->',
  ])('turns %s into one tag and back', (markdown) => {
    const masked = maskInline(markdown)
    expect(masked).toContain('<x-raw v="')
    expect(masked).not.toMatch(/<math|images\/a\.png\)/)
    expect(unmaskInline(masked)).toBe(markdown)
  })
})

describe('usesImage', () => {
  it('matches the whole image name', () => {
    expect(usesImage('![](images/a.jpg){alt="A"}', 'a.jpg')).toBe(true)
    expect(usesImage('![](images/a.jpg2){alt="A"}', 'a.jpg')).toBe(false)
  })
})
