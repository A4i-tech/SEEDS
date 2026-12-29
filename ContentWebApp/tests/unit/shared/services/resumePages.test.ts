import { beforeEach, describe, expect, it } from 'vitest'

import {
  clearAllResumePages,
  clearResumePage,
  loadResumePage,
  saveResumePage,
} from '@shared/services/resumePages'

describe('resumePages', () => {
  beforeEach(() => localStorage.clear())

  it('loads page 0 when nothing is stored', () => {
    expect(loadResumePage('a')).toBe(0)
  })

  it('loads what was saved', () => {
    saveResumePage('a', 3)
    expect(loadResumePage('a')).toBe(3)
  })

  it.each(['abc', '-2', '1.5'])('loads page 0 for the stored value %s', (value) => {
    localStorage.setItem('remediate-page:a', value)
    expect(loadResumePage('a')).toBe(0)
  })

  it('clears one job and leaves the others', () => {
    saveResumePage('a', 1)
    saveResumePage('b', 2)
    clearResumePage('a')
    expect(loadResumePage('a')).toBe(0)
    expect(loadResumePage('b')).toBe(2)
  })

  it('clears every job but no unrelated key', () => {
    saveResumePage('a', 1)
    saveResumePage('b', 2)
    localStorage.setItem('other', 'x')
    clearAllResumePages()
    expect(loadResumePage('a')).toBe(0)
    expect(loadResumePage('b')).toBe(0)
    expect(localStorage.getItem('other')).toBe('x')
  })
})
