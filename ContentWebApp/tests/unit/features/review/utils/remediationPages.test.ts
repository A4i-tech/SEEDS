import { describe, expect, it } from 'vitest'

import { joinPages, splitBlocks, splitIntoPages } from '@features/review/utils/remediationPages'

describe('splitIntoPages', () => {
  it('returns no pages for an empty string', () => {
    expect(splitIntoPages('')).toEqual([])
  })

  it('keeps each page marker apart from the page text', () => {
    expect(splitIntoPages('<!-- page 1 -->\n\na\n\n<!-- page 3 -->\n\nb')).toEqual([
      { pageNum: 1, marker: '<!-- page 1 -->', content: 'a' },
      { pageNum: 3, marker: '<!-- page 3 -->', content: 'b' },
    ])
  })

  it('chunks unmarked markdown at paragraph boundaries', () => {
    const paragraph = 'x'.repeat(1000)
    const pages = splitIntoPages(Array(8).fill(paragraph).join('\n\n'))
    expect(pages.length).toBeGreaterThan(1)
    expect(pages.map((p) => p.pageNum)).toEqual(pages.map((_, i) => i + 1))
    expect(pages.every((p) => p.marker === '' && p.content.length <= 3500)).toBe(true)
  })
})

describe('joinPages', () => {
  it('puts the markers back', () => {
    const markdown = '<!-- page 1 -->\n\na\n\n<!-- page 2 -->\n\n<!-- page 3 -->\n\nc'
    expect(joinPages(splitIntoPages(markdown))).toBe(markdown)
  })
})

describe('splitBlocks', () => {
  it('keeps math, code and loose lists with blank lines in one block each', () => {
    const blocks = ['Text', '$$\na\n\nb\n$$', '```\nc\n\nd\n```', '- e\n\n- f']
    expect(splitBlocks(blocks.join('\n\n'))).toEqual(blocks)
  })
})
