import { act, renderHook } from '@testing-library/react'
import { beforeEach, describe, expect, it } from 'vitest'

import { useResumePage } from '@features/review/hooks/useResumePage'
import { saveResumePage } from '@shared/services/resumePages'

describe('useResumePage', () => {
  beforeEach(() => localStorage.clear())

  it('starts at page 0 when nothing is stored', () => {
    const { result } = renderHook(() => useResumePage('job1', 4))
    expect(result.current[0]).toBe(0)
  })

  it('restores the stored page', () => {
    saveResumePage('job1', 2)
    const { result } = renderHook(() => useResumePage('job1', 4))
    expect(result.current[0]).toBe(2)
  })

  it('clamps a stored page past the last page', () => {
    saveResumePage('job1', 9)
    const { result } = renderHook(() => useResumePage('job1', 4))
    expect(result.current[0]).toBe(3)
  })

  it('returns 0 while pages load, then the stored page', () => {
    saveResumePage('job1', 2)
    const { result, rerender } = renderHook(({ count }) => useResumePage('job1', count), {
      initialProps: { count: 0 },
    })
    expect(result.current[0]).toBe(0)
    rerender({ count: 4 })
    expect(result.current[0]).toBe(2)
  })

  it('persists a page change', () => {
    const { result } = renderHook(() => useResumePage('job1', 4))
    act(() => result.current[1](3))
    expect(result.current[0]).toBe(3)
    expect(localStorage.getItem('remediate-page:job1')).toBe('3')
  })
})
