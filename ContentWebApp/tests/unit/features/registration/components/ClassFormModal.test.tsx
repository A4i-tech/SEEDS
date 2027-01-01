import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { renderWithProviders } from '../../../test-utils/renderWithProviders'
import { ClassFormModal } from '@features/registration/components/ClassFormModal'
import type { TeacherClass } from '@features/registration/types/registration.types'
import { ApiError, apiClient } from '@shared/services/apiClient'

vi.mock('@shared/services/apiClient', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@shared/services/apiClient')>()),
  apiClient: { get: vi.fn(), post: vi.fn() },
}))

const students = [{ id: 's1', name: 'Ravi', phone_number: '9000000001', school_id: 'sc1' }]
const stored: TeacherClass = {
  id: 'c1',
  name: '6A',
  students: ['s1', 'deleted'],
  section: 'A',
  identity: { grade: 6, subject: 'Science', board: 'CBSE', medium: 'English' },
}

const renderForm = (item?: TeacherClass) => {
  const onClose = vi.fn()
  renderWithProviders(<ClassFormModal teacherId="t1" item={item} students={students} onClose={onClose} />)
  return onClose
}
const save = () => userEvent.click(screen.getByRole('button', { name: 'Save' }))
const type = (label: RegExp, value: string) => userEvent.type(screen.getByRole('textbox', { name: label }), value)

describe('ClassFormModal', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(apiClient.get).mockResolvedValue({ data: [] })
    vi.mocked(apiClient.post).mockResolvedValue({ data: stored })
  })

  it('sends nothing without a student', async () => {
    renderForm()
    await type(/class name/i, '6A')
    await save()

    expect(await screen.findByText('Add at least one student.')).toBeInTheDocument()
    expect(apiClient.post).not.toHaveBeenCalled()
  })

  it('sends nothing when only some of grade, subject, board and medium are filled', async () => {
    renderForm({ ...stored, identity: null })
    await type(/subject/i, 'Science')
    await save()

    expect(await screen.findByText(/fill in grade, subject, board and medium together/i)).toBeInTheDocument()
    expect(apiClient.post).not.toHaveBeenCalled()
  })

  it('sends a new class without class details and closes', async () => {
    const onClose = renderForm()
    await type(/class name/i, ' 6A ')
    await type(/section/i, 'b-1')
    await userEvent.click(screen.getByRole('combobox', { name: /students/i }))
    await userEvent.click(await screen.findByRole('option', { name: /ravi/i, hidden: true }))
    await save()

    await waitFor(() => expect(onClose).toHaveBeenCalled())
    expect(apiClient.post).toHaveBeenCalledWith('/teacher/t1/classes', {
      name: '6A',
      students: ['s1'],
      section: 'B1',
      identity: null,
    })
  })

  it('sends the grade as a number', async () => {
    const onClose = renderForm({ ...stored, identity: null })
    await userEvent.click(screen.getByRole('combobox', { name: /grade/i }))
    await userEvent.click(await screen.findByRole('option', { name: '7', hidden: true }))
    await type(/subject/i, 'Maths')
    await type(/board/i, 'CBSE')
    await type(/medium/i, 'English')
    await save()

    await waitFor(() => expect(onClose).toHaveBeenCalled())
    expect(vi.mocked(apiClient.post).mock.calls[0][1]).toMatchObject({
      identity: { grade: 7, subject: 'Maths', board: 'CBSE', medium: 'English' },
    })
  })

  it('keeps a stored member that has no student record', async () => {
    const onClose = renderForm(stored)
    await save()

    await waitFor(() => expect(onClose).toHaveBeenCalled())
    expect(apiClient.post).toHaveBeenCalledWith('/teacher/t1/classes', {
      id: 'c1',
      name: '6A',
      students: ['s1', 'deleted'],
      section: 'A',
      identity: { grade: 6, subject: 'Science', board: 'CBSE', medium: 'English' },
    })
  })

  it('shows the server message for a refused class', async () => {
    const message = "Your class '6A' already has grade 6, section A, Science. Change the section or edit that class."
    vi.mocked(apiClient.post).mockRejectedValue(new ApiError(409, message, 'DUPLICATE_SECTION'))
    const onClose = renderForm(stored)
    await save()

    expect(await screen.findByText(message)).toBeInTheDocument()
    expect(onClose).not.toHaveBeenCalled()
  })
})
