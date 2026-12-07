import { screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { renderWithProviders } from '../../../test-utils/renderWithProviders'
import { useAuthStore } from '@features/auth/store/useAuthStore'
import { useJobs } from '@features/jobs/hooks/useJobs'
import { useLibrary } from '@features/library/hooks/useLibrary'
import { HomeScreen } from '@features/home/screens/HomeScreen'

vi.mock('@tanstack/react-router', () => ({
  Link: ({ to, children }: { to: string; children: React.ReactNode }) => <a href={to}>{children}</a>,
}))
vi.mock('@features/jobs/hooks/useJobs')
vi.mock('@features/library/hooks/useLibrary')

function mockStates(status: 'loading' | 'done') {
  vi.mocked(useJobs).mockReturnValue(status === 'loading' ? { status } : { status, data: [], books: [] })
  vi.mocked(useLibrary).mockReturnValue({
    state: { status },
    content: [],
    syncAll: vi.fn(),
    syncingAll: false,
  } as unknown as ReturnType<typeof useLibrary>)
}

describe('HomeScreen', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    useAuthStore.setState({ status: 'authenticated', role: 'tenant' })
  })

  it('shows a loading state, not the empty messages, until the data has loaded', () => {
    mockStates('loading')
    renderWithProviders(<HomeScreen />)
    expect(screen.getAllByText('Loading…')).toHaveLength(2)
    expect(screen.queryByText('Nothing needs attention.')).toBeNull()
    expect(screen.queryByText('No content yet.')).toBeNull()
  })

  it('shows the empty messages once the data has loaded and is empty', () => {
    mockStates('done')
    renderWithProviders(<HomeScreen />)
    expect(screen.getByText('Nothing needs attention.')).toBeInTheDocument()
    expect(screen.getByText('No content yet.')).toBeInTheDocument()
    expect(screen.queryByText('Loading…')).toBeNull()
  })

  it('announces both sections through a status region', () => {
    mockStates('done')
    renderWithProviders(<HomeScreen />)
    expect(screen.getAllByRole('status')).toHaveLength(2)
  })
})
