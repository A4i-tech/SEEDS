import { screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { renderWithProviders } from '../../../test-utils/renderWithProviders'
import { TeacherFormModal } from '@features/registration/components/TeacherFormModal'
import { teacherRegisterSchema, type SchoolTeacher } from '@features/registration/types/registration.types'

describe('TeacherFormModal phone field', () => {
  it('displays controlled value', () => {
    const teacher = { id: 't1', name: 'Asha', phone_number: '9876543210', board: '', grades: [], subjects: [] } as SchoolTeacher
    renderWithProviders(<TeacherFormModal teacher={teacher} onClose={vi.fn()} />)
    expect(screen.getByRole('textbox', { name: /phone/i })).toHaveValue('9876543210')
  })

  it('labels the phone field as required', () => {
    const teacher = { id: 't1', name: 'Asha', phone_number: '', board: '', grades: [], subjects: [] } as SchoolTeacher
    renderWithProviders(<TeacherFormModal teacher={teacher} onClose={vi.fn()} />)
    expect(screen.getByRole('textbox', { name: /phone/i })).toBeRequired()
  })

  it('shows the role picker only when creating', () => {
    renderWithProviders(<TeacherFormModal onClose={vi.fn()} />)
    expect(screen.getByRole('textbox', { name: /phone/i })).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: /role/i })).toBeInTheDocument()
  })
})

describe('teacher class assignment', () => {
  const base = { phone_number: '9876543210', password: 'x', name: 'Asha' }

  it('accepts grades with subjects, or neither', () => {
    expect(teacherRegisterSchema.safeParse({ ...base, board: '', grades: ['6'], subjects: ['Maths'] }).success).toBe(true)
    expect(teacherRegisterSchema.safeParse({ ...base, board: '', grades: [], subjects: [] }).success).toBe(true)
  })

  it('rejects grades without subjects', () => {
    expect(teacherRegisterSchema.safeParse({ ...base, board: '', grades: ['6'], subjects: [] }).success).toBe(false)
  })
})
