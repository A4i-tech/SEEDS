import { screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { renderWithProviders } from '../../../test-utils/renderWithProviders'
import { useAuthStore } from '@features/auth/store/useAuthStore'
import { RegistrationScreen } from '@features/registration/screens/RegistrationScreen'

vi.mock('@features/registration/components/RegistrationCards', () => ({
  RegistrationCards: ({ sections }: { sections: readonly string[] }) => <div>{sections.join(',')}</div>,
}))
vi.mock('@features/registration/screens/SchoolListScreen', () => ({ SchoolListScreen: () => null }))
vi.mock('@features/registration/screens/StudentListScreen', () => ({ StudentListScreen: () => null }))
vi.mock('@features/registration/screens/TeacherListScreen', () => ({ TeacherListScreen: () => null }))
vi.mock('@features/registration/screens/VolunteerScreen', () => ({ VolunteerScreen: () => null }))
vi.mock('@features/registration/screens/CoAdminScreen', () => ({ CoAdminScreen: () => null }))

describe('RegistrationScreen sections', () => {
  beforeEach(() => {
    useAuthStore.setState({ status: 'authenticated', schoolId: '' })
  })

  it('shows co-admins to the tenant owner', () => {
    useAuthStore.setState({ role: 'tenant' })
    renderWithProviders(<RegistrationScreen />)
    expect(screen.getByText('schools,volunteers,coAdmins')).toBeTruthy()
  })

  it('hides co-admins from a co-admin', () => {
    useAuthStore.setState({ role: 'co_admin' })
    renderWithProviders(<RegistrationScreen />)
    expect(screen.getByText('schools,volunteers')).toBeTruthy()
  })
})
