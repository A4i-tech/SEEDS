import { fireEvent, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { renderWithProviders } from '../../../test-utils/renderWithProviders'
import { useAuthStore } from '@features/auth/store/useAuthStore'
import { CreateUploadScreen } from '@features/create/screens/CreateUploadScreen'

const navigate = vi.hoisted(() => vi.fn())

vi.mock('@tanstack/react-router', () => ({
  useNavigate: () => navigate,
  Link: ({ to, children }: { to: string; children: React.ReactNode }) => <a href={to}>{children}</a>,
}))

vi.mock('@shared/services/languages', () => ({
  getLanguages: vi.fn().mockResolvedValue([{ code: 'en', name: 'English' }]),
}))

const mutate = vi.fn()

vi.mock('@features/create/hooks/useCreateContent', () => ({
  useCreateContentAudio: () => ({ mutate, isPending: false }),
}))

vi.mock('@shared/components/ConfirmDialog', () => ({
  openConfirmDialog: ({ onConfirm }: { onConfirm: () => void }) => onConfirm(),
}))

async function selectOption(comboboxName: string, optionName: string) {
  fireEvent.mouseDown(screen.getByRole('combobox', { name: comboboxName }))
  fireEvent.click(await screen.findByRole('option', { name: optionName, hidden: true }))
}

function fillValidForm({ fileName = 'clip.mp3', mime = 'audio/mpeg' }: { fileName?: string; mime?: string } = {}) {
  fireEvent.change(screen.getByRole('textbox', { name: 'Title' }), { target: { value: 'River Song' } })
  fireEvent.change(screen.getByRole('textbox', { name: 'Theme' }), { target: { value: 'Nature' } })
  const input = document.querySelector('input[type="file"]') as HTMLInputElement
  fireEvent.change(input, { target: { files: [new File(['audio'], fileName, { type: mime })] } })
  return { input }
}

describe('CreateUploadScreen file guard', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    useAuthStore.setState({ status: 'authenticated', role: 'tenant' })
  })

  it('rejects a file that is neither mp3 nor txt with a field error and never uploads', async () => {
    renderWithProviders(<CreateUploadScreen />)
    await selectOption('Experience type', 'Story')
    await selectOption('Language', 'English')
    fillValidForm({ fileName: 'clip.wav', mime: 'audio/wav' })
    fireEvent.click(screen.getByRole('button', { name: 'Save to Library' }))
    expect(await screen.findByText('Only .mp3 and .txt files are allowed.')).toBeInTheDocument()
    expect(mutate).not.toHaveBeenCalled()
  })

  it('accepts an .mp3 file (case-insensitive) and uploads after confirm', async () => {
    renderWithProviders(<CreateUploadScreen />)
    await selectOption('Experience type', 'Story')
    await selectOption('Language', 'English')
    fillValidForm({ fileName: 'Clip.MP3' })
    fireEvent.click(screen.getByRole('button', { name: 'Save to Library' }))
    await waitFor(() => expect(mutate).toHaveBeenCalledTimes(1))
    expect(mutate.mock.calls[0][0].file.name).toBe('Clip.MP3')
  })

  it('accepts a .txt file and uploads after confirm', async () => {
    renderWithProviders(<CreateUploadScreen />)
    await selectOption('Experience type', 'Story')
    await selectOption('Language', 'English')
    fillValidForm({ fileName: 'book.txt', mime: 'text/plain' })
    fireEvent.click(screen.getByRole('button', { name: 'Save to Library' }))
    await waitFor(() => expect(mutate).toHaveBeenCalledTimes(1))
    expect(mutate.mock.calls[0][0].file.name).toBe('book.txt')
  })

  it('sends is_pull_model from the Serve on IVR checkbox', async () => {
    renderWithProviders(<CreateUploadScreen />)
    await selectOption('Experience type', 'Story')
    await selectOption('Language', 'English')
    fillValidForm()
    fireEvent.click(screen.getByRole('checkbox', { name: 'Serve on IVR (pull model)' }))
    fireEvent.click(screen.getByRole('button', { name: 'Save to Library' }))
    await waitFor(() => expect(mutate).toHaveBeenCalledTimes(1))
    expect(mutate.mock.calls[0][0].payload.is_pull_model).toBe(true)
  })

  it('links back to Create and cancels to /create', () => {
    renderWithProviders(<CreateUploadScreen />)
    expect(screen.getByRole('link', { name: 'Create' })).toHaveAttribute('href', '/create')
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(navigate).toHaveBeenCalledWith({ to: '/create' })
  })

  it('accepts a dropped mp3 on the drop zone', () => {
    renderWithProviders(<CreateUploadScreen />)
    const file = new File(['x'], 'a.mp3')
    fireEvent.drop(screen.getByTestId('audio-dropzone'), { dataTransfer: { files: [file] } })
    expect(screen.getByText('a.mp3')).toBeInTheDocument()
  })

  it('rejects a dropped wav on submit without opening a dialog', async () => {
    renderWithProviders(<CreateUploadScreen />)
    await selectOption('Experience type', 'Story')
    await selectOption('Language', 'English')
    fireEvent.change(screen.getByRole('textbox', { name: 'Title' }), { target: { value: 'River Song' } })
    fireEvent.change(screen.getByRole('textbox', { name: 'Theme' }), { target: { value: 'Nature' } })
    fireEvent.drop(screen.getByTestId('audio-dropzone'), { dataTransfer: { files: [new File(['x'], 'a.wav')] } })
    fireEvent.click(screen.getByRole('button', { name: 'Save to Library' }))
    expect(await screen.findByText('Only .mp3 and .txt files are allowed.')).toBeInTheDocument()
    expect(mutate).not.toHaveBeenCalled()
  })
})
