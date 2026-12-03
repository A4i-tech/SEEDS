import { fireEvent, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { renderWithProviders } from '../../../test-utils/renderWithProviders'
import { useAuthStore } from '@features/auth/store/useAuthStore'
import type { AudioContentItem } from '@features/library/types/content.types'
import { getDeviceTypes, getPushStatus, pushToDevice } from '@features/push/api/push'
import { PushPanel } from '@features/push/components/PushPanel'

vi.mock('@features/push/api/push', () => ({
  getDeviceTypes: vi.fn(),
  pushToDevice: vi.fn(),
  getPushStatus: vi.fn(),
}))

function item(fileUrl: string, isProcessed = true): AudioContentItem {
  return { id: 'c1', type: 'story', is_processed: isProcessed, file_url: fileUrl, audio_content: [] } as unknown as AudioContentItem
}

async function openDeviceTypes() {
  fireEvent.mouseDown(await screen.findByRole('combobox', { name: 'Device type' }))
}

describe('PushPanel', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    useAuthStore.setState({ status: 'authenticated', role: 'tenant' })
    vi.mocked(getDeviceTypes).mockResolvedValue([
      { device_type: 'hexis', provider: 'vembi', accepted_file: 'text' },
      { device_type: 'iris', provider: 'vembi', accepted_file: 'audio' },
    ])
  })

  it('offers only the device types that take a text file', async () => {
    renderWithProviders(<PushPanel item={item('https://x/output-container/t/c/book.txt')} />)
    await openDeviceTypes()
    expect(await screen.findByRole('option', { name: 'hexis', hidden: true })).toBeInTheDocument()
    expect(screen.queryByRole('option', { name: 'iris', hidden: true })).toBeNull()
  })

  it('offers only the device types that take an audio file', async () => {
    renderWithProviders(<PushPanel item={item('https://x/output-container/story.wav')} />)
    await openDeviceTypes()
    expect(await screen.findByRole('option', { name: 'iris', hidden: true })).toBeInTheDocument()
    expect(screen.queryByRole('option', { name: 'hexis', hidden: true })).toBeNull()
  })

  it('pushes the content to the chosen device and shows the status', async () => {
    vi.mocked(pushToDevice).mockResolvedValue({ source_id: 's1', status: 'PROCESSING' })
    vi.mocked(getPushStatus).mockResolvedValue({ source_id: 's1', status: 'SUCCESS' })
    renderWithProviders(<PushPanel item={item('https://x/output-container/t/c/book.txt')} />)
    await openDeviceTypes()
    fireEvent.click(await screen.findByRole('option', { name: 'hexis', hidden: true }))
    fireEvent.change(screen.getByRole('textbox', { name: 'Device ID' }), { target: { value: '2000' } })
    fireEvent.click(screen.getByRole('button', { name: 'Push' }))
    await waitFor(() => expect(pushToDevice).toHaveBeenCalledTimes(1))
    expect(vi.mocked(pushToDevice).mock.calls[0][0]).toMatchObject({ content_id: 'c1', device_id: '2000', device_type: 'hexis' })
    expect(await screen.findByText('Status: SUCCESS')).toBeInTheDocument()
  })

  it('reuses the key on a retry after a failure and renews it after a success', async () => {
    vi.mocked(pushToDevice)
      .mockRejectedValueOnce(new Error('timeout'))
      .mockResolvedValue({ source_id: 's1', status: 'PROCESSING' })
    vi.mocked(getPushStatus).mockResolvedValue({ source_id: 's1', status: 'PROCESSING' })
    renderWithProviders(<PushPanel item={item('https://x/output-container/t/c/book.txt')} />)
    await openDeviceTypes()
    fireEvent.click(await screen.findByRole('option', { name: 'hexis', hidden: true }))
    fireEvent.change(screen.getByRole('textbox', { name: 'Device ID' }), { target: { value: '2000' } })
    const push = screen.getByRole('button', { name: 'Push' })
    fireEvent.click(push)
    await waitFor(() => expect(pushToDevice).toHaveBeenCalledTimes(1))
    fireEvent.click(push)
    await waitFor(() => expect(pushToDevice).toHaveBeenCalledTimes(2))
    await screen.findByText('Status: PROCESSING')
    fireEvent.click(push)
    await waitFor(() => expect(pushToDevice).toHaveBeenCalledTimes(3))
    const keys = vi.mocked(pushToDevice).mock.calls.map((call) => call[0].idempotency_key)
    expect(keys[1]).toBe(keys[0])
    expect(keys[2]).not.toBe(keys[0])
  })

  it('asks for a device ID and does not push without one', async () => {
    renderWithProviders(<PushPanel item={item('https://x/output-container/t/c/book.txt')} />)
    await openDeviceTypes()
    fireEvent.click(await screen.findByRole('option', { name: 'hexis', hidden: true }))
    fireEvent.click(screen.getByRole('button', { name: 'Push' }))
    expect(await screen.findByText('Required')).toBeInTheDocument()
    expect(pushToDevice).not.toHaveBeenCalled()
  })

  it('does not offer a push before the content is processed', () => {
    renderWithProviders(<PushPanel item={item('', false)} />)
    expect(screen.getByText('The content must be processed and have a file before it can be pushed.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Push' })).toBeNull()
  })
})
