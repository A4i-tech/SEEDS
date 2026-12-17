import { describe, expect, it } from 'vitest'
import { describeRaw, maskRaw, unmaskRaw } from '@features/review/utils/rawTokens'

const SAMPLE = [
  '<!-- page 3 -->',
  '',
  '# ಪರಿವಿಡಿ',
  '',
  'AB > DE and $\\angle B = \\angle E$ and <math><mi>x</mi></math>',
  '',
  '- <image id="abc"/>',
  '',
  '![](images/a_img.jpg){alt="alt text"}',
].join('\n')

describe('rawTokens', () => {
  it('hides comments, image tags, inline math and the > and \\ characters, and leaves a figure line', () => {
    const tokens: string[] = []
    const text = maskRaw(SAMPLE, tokens)
    expect(text).toBe(
      [
        'RAWTOKEN0END',
        '',
        '# ಪರಿವಿಡಿ',
        '',
        'AB RAWTOKEN1END DE and RAWTOKEN2END and RAWTOKEN3END',
        '',
        '- RAWTOKEN4END',
        '',
        '![](images/a_img.jpg){alt="alt text"}',
      ].join('\n'),
    )
    expect(tokens).toEqual([
      '<!-- page 3 -->',
      '>',
      '$\\angle B = \\angle E$',
      '<math><mi>x</mi></math>',
      '<image id="abc"/>',
    ])
  })

  it('keeps a > that starts a line as a quote and still hides every other >', () => {
    const tokens: string[] = []
    const text = maskRaw('> quoted\n>\n> > nested\n\nAB > DE', tokens)
    expect(text).toBe('> quoted\n>\n> > nested\n\nAB RAWTOKEN0END DE')
    expect(tokens).toEqual(['>'])
  })

  it('restores the original markdown exactly', () => {
    const tokens: string[] = []
    expect(unmaskRaw(maskRaw(SAMPLE, tokens), tokens)).toBe(SAMPLE)
  })

  it.each([
    '![Fig. 1](images/p-1.png){alt="The word \\"scale\\" is printed"}',
    '![](images/p-1.png){alt="A plant"}',
    '$$a = b$$',
    '$$\na = b\n$$',
  ])('leaves the block %s as it is', (block) => {
    const tokens: string[] = []
    expect(maskRaw(`Intro\n\n${block}\n\nOutro`, tokens)).toBe(`Intro\n\n${block}\n\nOutro`)
    expect(tokens).toEqual([])
  })

  it('masks an image that has text after it on its line', () => {
    const tokens: string[] = []
    expect(maskRaw('![a](images/x.png) then text', tokens)).toBe('RAWTOKEN0END then text')
    expect(tokens).toEqual(['![a](images/x.png)'])
  })

  it('describes tokens for the editor chips', () => {
    expect(describeRaw('<!-- page 7 -->')).toEqual({ kind: 'page', page: '7' })
    expect(describeRaw('<image id="x"/>').kind).toBe('figure')
    expect(describeRaw('![a](b.jpg)').kind).toBe('figure')
    expect(describeRaw('$x$').kind).toBe('math')
    expect(describeRaw('>').kind).toBe('char')
  })
})
