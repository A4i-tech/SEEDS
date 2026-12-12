import { act, renderHook } from '@testing-library/react'
import type { KeyboardEvent } from 'react'
import { describe, expect, it, vi } from 'vitest'

import { useReorder } from '@shared/hooks/useReorder'

const items = [{ id: 'a' }, { id: 'b' }, { id: 'c' }]
const announce = (item: { id: string }, position: number, total: number) => `${item.id} ${position}/${total}`
const key = (init: Partial<KeyboardEvent<HTMLElement>>) => ({ preventDefault: vi.fn(), ...init }) as unknown as KeyboardEvent<HTMLElement>

describe('useReorder', () => {
  it('moves an item, reports the new order and announces the position', () => {
    const onChange = vi.fn()
    const { result } = renderHook(() => useReorder(items, onChange, announce))
    act(() => result.current.move(0, 2))
    expect(onChange).toHaveBeenCalledWith([{ id: 'b' }, { id: 'c' }, { id: 'a' }])
    expect(result.current.announcement).toBe('a 3/3')
  })

  it('ignores a move outside the list', () => {
    const onChange = vi.fn()
    const { result } = renderHook(() => useReorder(items, onChange, announce))
    act(() => result.current.move(0, -1))
    act(() => result.current.move(2, 3))
    expect(onChange).not.toHaveBeenCalled()
  })

  it('moves on Alt+arrow and ignores a plain arrow', () => {
    const onChange = vi.fn()
    const { result } = renderHook(() => useReorder(items, onChange, announce))
    act(() => result.current.handleKeyDown(key({ key: 'ArrowDown' }), 0))
    expect(onChange).not.toHaveBeenCalled()
    act(() => result.current.handleKeyDown(key({ key: 'ArrowDown', altKey: true }), 0))
    expect(onChange).toHaveBeenCalledWith([{ id: 'b' }, { id: 'a' }, { id: 'c' }])
  })
})
