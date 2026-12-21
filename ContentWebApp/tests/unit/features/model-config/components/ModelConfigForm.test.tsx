import { fireEvent, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { renderWithProviders } from '../../../test-utils/renderWithProviders'
import { ModelConfigForm } from '@features/model-config/components/ModelConfigForm'
import type { ModelConfig } from '@features/model-config/types/modelConfig.types'

const config: ModelConfig = {
  config_id: 'c1',
  language: 'kn',
  subject: null,
  tasks: { ocr: { engine: 'mistral', model: 'old', base_url: 'https://x.example', api_key_masked: '****abcd' } },
  created_at: '',
  updated_at: '',
}

const languageOptions = [{ value: 'kn', label: 'Kannada' }]

function renderForm(props: Partial<React.ComponentProps<typeof ModelConfigForm>>) {
  const onSubmit = vi.fn()
  renderWithProviders(
    <ModelConfigForm languageOptions={languageOptions} saving={false} error="" onSubmit={onSubmit} onCancel={vi.fn()} {...props} />,
  )
  return onSubmit
}

describe('ModelConfigForm', () => {
  it('sends no api_key on edit when the key field is empty, and shows the masked key as placeholder', async () => {
    const onSubmit = renderForm({ config })
    expect(screen.getAllByPlaceholderText('****abcd')).toHaveLength(1)
    fireEvent.change(screen.getAllByLabelText('Model')[0], { target: { value: 'new' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(onSubmit).toHaveBeenCalled())
    expect(onSubmit.mock.calls[0][0].tasks).toEqual({
      ocr: { engine: 'mistral', model: 'new', base_url: 'https://x.example' },
    })
  })

  it('drops a whitespace-only api key and trims a real one', async () => {
    const onSubmit = renderForm({})
    fireEvent.change(screen.getByLabelText('Subject'), { target: { value: 'Science' } })
    fireEvent.change(screen.getAllByLabelText('API key')[0], { target: { value: '   ' } })
    fireEvent.change(screen.getAllByLabelText('API key')[1], { target: { value: ' sk-1 ' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create' }))
    await waitFor(() => expect(onSubmit).toHaveBeenCalled())
    expect(onSubmit.mock.calls[0][0].tasks).toEqual({ verify: { api_key: 'sk-1' } })
  })

  it('refuses a new entry with neither language nor subject', async () => {
    const onSubmit = renderForm({})
    fireEvent.click(screen.getByRole('button', { name: 'Create' }))
    expect(await screen.findByText('Choose a language or type a subject. At least one is required.')).toBeInTheDocument()
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('accepts a subject alone', async () => {
    const onSubmit = renderForm({})
    fireEvent.change(screen.getByLabelText('Subject'), { target: { value: 'Science' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create' }))
    await waitFor(() => expect(onSubmit).toHaveBeenCalled())
    expect(onSubmit.mock.calls[0][0]).toMatchObject({ language: '', subject: 'Science' })
  })
})
