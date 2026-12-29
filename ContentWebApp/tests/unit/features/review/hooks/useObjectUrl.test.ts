import { renderHook } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { useObjectUrl } from '@features/review/hooks/useObjectUrl'

describe('useObjectUrl', () => {
  it('drops the revoked URL once the blob is gone', () => {
    const blob = new Blob()
    const { result, rerender } = renderHook((value?: Blob) => useObjectUrl(value), { initialProps: blob })
    expect(result.current).toBe('blob:test')
    expect(URL.revokeObjectURL).not.toHaveBeenCalled()
    rerender(undefined)
    expect(result.current).toBe('')
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:test')
  })
})
