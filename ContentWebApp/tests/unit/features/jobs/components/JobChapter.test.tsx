import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import i18n from '@shared/i18n'
import { useAuthStore } from '@features/auth/store/useAuthStore'
import { JobChapter } from '@features/jobs/components/JobChapter'
import { apiClient } from '@shared/services/apiClient'
import { volunteerRole } from '@shared/utils/jwt'

import { renderWithProviders } from '../../../test-utils/renderWithProviders'

const catalog = {
  board_code: 'cbse', board_name: 'CBSE', state: null, class: 6, subject: 'science',
  medium: 'english', book_title: 'Curiosity', edition: '2024', number: 3, title: 'Food',
}
const item = { title: '', status: 'verified', verified_at: '2026-01-01T00:00:00Z' }
const responses: Record<string, unknown> = {
  '/textbook-remediation/jobs/j1': { source_name: 'a.pdf', status: 'verified', catalog },
  '/textbook-remediation/jobs/j1/alternatives': {
    items: [
      { ...item, job_id: 'j1', source_name: 'a.pdf', chosen: true },
      { ...item, job_id: 'j2', source_name: 'b.pdf', chosen: false },
    ],
  },
  '/textbook-remediation/jobs/j1/compare': {
    blocks: [
      { op: 'equal', left: ['same'], right: ['same'] },
      { op: 'insert', left: [], right: ['extra paragraph'] },
    ],
  },
}

beforeEach(() => {
  useAuthStore.setState({ status: 'authenticated', role: 'tenant' })
  vi.spyOn(apiClient, 'get').mockImplementation(async <T,>(path: string) => ({ data: responses[path] as T }))
})

describe('JobChapter', () => {
  it('shows the differences with a text label and lets an admin choose the other version', async () => {
    const post = vi.spyOn(apiClient, 'post').mockResolvedValue({ data: {} })
    renderWithProviders(<JobChapter jobId="j1" />)

    await userEvent.click(
      await screen.findByRole('button', { name: i18n.t('chapters.differencesLabel', { name: 'b.pdf' }) }),
    )
    expect(await screen.findByText(i18n.t('chapters.ops.insert', { index: 1, name: 'b.pdf' }))).toBeInTheDocument()
    expect(screen.queryByText('same')).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: 'Choose b.pdf' }))

    expect(post).toHaveBeenCalledWith('/textbook-remediation/jobs/j2/catalog/choose')
  })

  it('gives a volunteer no mapping or choose controls', async () => {
    useAuthStore.setState({ status: 'authenticated', role: volunteerRole })
    renderWithProviders(<JobChapter jobId="j1" />)

    await screen.findByText(i18n.t('chapters.mapped', { number: 3, title: 'Food' }))

    expect(screen.queryByRole('button')).toBeNull()
    expect(apiClient.get).toHaveBeenCalledTimes(1)
  })
})
