import { act, fireEvent, screen, waitFor } from '@testing-library/react'
import { focusManager } from '@tanstack/react-query'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { renderWithProviders } from '../../../test-utils/renderWithProviders'
import { useAuthStore } from '@features/auth/store/useAuthStore'
import { approveReview, getArtifactMarkdown, getReviewJob, getReviewSummary, saveReviewDraft } from '@features/review/api/review'
import { loadResumePage, saveResumePage } from '@shared/services/resumePages'
import { useBlocker } from '@tanstack/react-router'
import { ReviewRemediateScreen } from '@features/review/screens/ReviewRemediateScreen'

vi.mock('@tanstack/react-router', () => ({
  useParams: () => ({ jobId: 'job-1' }),
  useNavigate: () => vi.fn(),
  useBlocker: vi.fn(),
  Link: ({ to, children }: { to: string; children: React.ReactNode }) => <a href={to}>{children}</a>,
}))
vi.mock('@features/review/api/review', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@features/review/api/review')>()),
  approveReview: vi.fn(),
  getArtifactMarkdown: vi.fn(),
  getReviewJob: vi.fn(),
  getReviewSummary: vi.fn(),
  saveReviewDraft: vi.fn(),
  getRemediationImage: vi.fn().mockResolvedValue(new Blob()),
}))

const job = {
  job_id: 'job-1',
  source_name: 'book.pdf',
  status: 'ready_to_review' as const,
  draft_remediated_md: '',
  error: '',
  translation_error: '',
  artifacts: {},
  language: 'auto',
  detected_language: '',
  stage_index: 3,
  stage_count: 3,
  progress: { message: '', percent: 0 },
  source_page_count: 0,
  models: { ocr: 'mistral-ocr', verify: '', block_tree: '', alt_text: '', translation: '' },
  metrics: { processed_pages: 4, diagrams_described: 0, tables_fixed: 0, flagged_items_count: 0 },
  created_at: '2026-01-01',
  finished_at: '',
  assigned_to: '',
  book_id: '',
  edit_accuracy: 0,
}

const summary = {
  job_id: 'job-1',
  status: 'ready_to_review',
  total_pages: 1,
  diagrams_described_count: 0,
  tables_fixed_count: 0,
  flagged_items_count: 0,
  diagrams: [],
  tables: [],
  flagged_items: [],
  incomplete: false,
}

const figure = { id: 'f-1', page: 1, image_name: 'p-1.jpg', alt_text: 'A plant', status: 'described', needs_check: false }
const placed = '![](images/p-1.jpg){alt="A plant"}'

async function click(name: string) {
  const button = await screen.findByRole('button', { name })
  await waitFor(() => expect(button).toBeEnabled())
  fireEvent.click(button)
}

function open(markdown: string, diagrams = [figure], raw = '') {
  vi.mocked(getReviewJob).mockResolvedValue(job)
  vi.mocked(getReviewSummary).mockResolvedValue({ ...summary, diagrams })
  vi.mocked(getArtifactMarkdown).mockImplementation(async (_, name) => (name === 'raw' ? raw : markdown))
  renderWithProviders(<ReviewRemediateScreen />)
}

const savedDraft = async () => {
  await click('Save draft')
  await waitFor(() => expect(saveReviewDraft).toHaveBeenCalled())
  return vi.mocked(saveReviewDraft).mock.calls[0][1]
}

describe('ReviewRemediateScreen', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
    useAuthStore.setState({ status: 'authenticated', role: 'tenant' })
    vi.mocked(getArtifactMarkdown).mockResolvedValue('text')
    vi.mocked(getReviewSummary).mockResolvedValue(summary)
  })

  it('does not show the job id while loading', () => {
    vi.mocked(getReviewJob).mockReturnValue(new Promise(() => {}))
    renderWithProviders(<ReviewRemediateScreen />)
    expect(screen.queryByText('job-1')).toBeNull()
  })

  it('shows the source name once loaded', async () => {
    vi.mocked(getReviewJob).mockResolvedValue(job)
    renderWithProviders(<ReviewRemediateScreen />)
    expect(await screen.findByText('book.pdf')).toBeTruthy()
    expect(screen.queryByText('job-1')).toBeNull()
  })

  it('keeps run details collapsed until opened', async () => {
    vi.mocked(getReviewJob).mockResolvedValue(job)
    renderWithProviders(<ReviewRemediateScreen />)
    const toggle = await screen.findByRole('button', { name: 'Run details' })
    expect(toggle.getAttribute('aria-expanded')).toBe('false')
    fireEvent.click(toggle)
    expect(toggle.getAttribute('aria-expanded')).toBe('true')
    expect(screen.getByText('mistral-ocr')).toBeTruthy()
  })

  it('puts one Download menu and the publish actions in the header, with no Back to queue', async () => {
    vi.mocked(getReviewJob).mockResolvedValue({ ...job, artifacts: { docx: 'u', pdf: 'u', tex: 'u' } })
    renderWithProviders(<ReviewRemediateScreen />)
    expect(await screen.findByRole('button', { name: 'Download' })).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Download Word' })).toBeNull()
    expect(screen.getByRole('button', { name: 'Save draft' })).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Back to queue' })).toBeNull()
  })

  it('has no separate Diagrams or Findings panels', async () => {
    vi.mocked(getReviewJob).mockResolvedValue(job)
    renderWithProviders(<ReviewRemediateScreen />)
    await screen.findByText('book.pdf')
    expect(screen.queryByText('Diagrams')).toBeNull()
    expect(screen.queryByText('Findings')).toBeNull()
  })

  it('offers the OCR text toggle beside the original scan', async () => {
    vi.mocked(getReviewJob).mockResolvedValue(job)
    renderWithProviders(<ReviewRemediateScreen />)
    expect(await screen.findByRole('button', { name: 'Show OCR text' })).toBeTruthy()
  })

  it('keeps the page markers out of the editor and saves them back around an edit', async () => {
    open('<!-- page 1 -->\n\nFirst\n\n<!-- page 2 -->\n\nSecond')
    await click('Add to page')
    expect(screen.getByRole('textbox', { name: 'Draft' }).textContent).not.toContain('page 1')
    expect(await screen.findByLabelText('Alt text')).toBeTruthy()
    expect(await savedDraft()).toBe(`<!-- page 1 -->\n\nFirst\n\n${placed}\n\n<!-- page 2 -->\n\nSecond`)
  })

  it('splits a draft without markers once, so inserted text is not duplicated', async () => {
    open(`${'a'.repeat(3460)}\n\n${'b'.repeat(100)}`, [], '<!-- page 1 -->\n\nExtra line')
    await click('Show OCR text')
    await click('Insert below current block')
    await click('Insert below current block')
    expect((await savedDraft()).split('Extra line')).toHaveLength(3)
  })

  it('keeps the loaded draft when the job data is fetched again', async () => {
    open('Old text', [])
    await screen.findByText('Old text')
    vi.mocked(getArtifactMarkdown).mockResolvedValue('New text')
    focusManager.setFocused(false)
    focusManager.setFocused(true)
    await waitFor(() => expect(getArtifactMarkdown).toHaveBeenCalledTimes(2))
    expect(screen.getByText('Old text')).toBeTruthy()
    focusManager.setFocused(undefined)
  })

  it('loads the draft afresh on each visit instead of pinning a cached one', async () => {
    vi.mocked(getReviewJob).mockResolvedValue({ ...job, draft_remediated_md: 'first visit' })
    const { rerender } = renderWithProviders(<ReviewRemediateScreen />)
    expect(await screen.findByText('first visit')).toBeTruthy()
    rerender(<></>)
    await act(() => new Promise((resolve) => setTimeout(resolve)))
    vi.mocked(getReviewJob).mockResolvedValue({ ...job, draft_remediated_md: 'published since' })
    rerender(<ReviewRemediateScreen />)
    expect(await screen.findByText('published since')).toBeTruthy()
  })

  it('offers only named figures that are nowhere in the draft', async () => {
    open(`<!-- page 1 -->\n\nFirst\n\n<!-- page 2 -->\n\n${placed}`, [figure, { ...figure, id: 'f-2', image_name: '' }])
    await screen.findByText('First')
    expect(screen.queryByRole('button', { name: 'Add to page' })).toBeNull()
  })

  it('warns when the figure list is incomplete', async () => {
    vi.mocked(getReviewJob).mockResolvedValue(job)
    vi.mocked(getReviewSummary).mockResolvedValue({ ...summary, incomplete: true })
    renderWithProviders(<ReviewRemediateScreen />)
    expect(await screen.findByText(/may be missing figures/)).toBeTruthy()
  })

  it('blocks editing and inserting while publishing', async () => {
    vi.mocked(approveReview).mockReturnValue(new Promise(() => {}))
    open('Text')
    await click('Verify & publish')
    await waitFor(() => expect(screen.getByRole('textbox', { name: 'Draft' }).closest('[inert]')).toBeTruthy())
    expect(screen.getByRole('button', { name: 'Add to page' })).toBeDisabled()
  })

  it('does not let a publish overlap a draft save', async () => {
    vi.mocked(saveReviewDraft).mockReturnValue(new Promise(() => {}))
    open('Text')
    await click('Add to page')
    await click('Save draft')
    await waitFor(() => expect(screen.getByRole('button', { name: 'Verify & publish' })).toBeDisabled())
  })

  it('publishes through one Verify & publish action', async () => {
    vi.mocked(getReviewJob).mockResolvedValue(job)
    renderWithProviders(<ReviewRemediateScreen />)
    expect(await screen.findByRole('button', { name: 'Verify & publish' })).toBeTruthy()
  })

  it('does not ask to confirm leaving while nothing is edited', async () => {
    vi.mocked(getReviewJob).mockResolvedValue(job)
    renderWithProviders(<ReviewRemediateScreen />)
    await screen.findByText('book.pdf')
    const options = vi.mocked(useBlocker).mock.calls.at(-1)![0] as { shouldBlockFn: () => boolean; enableBeforeUnload: () => boolean }
    expect(options.shouldBlockFn()).toBe(false)
    expect(options.enableBeforeUnload()).toBe(false)
  })

  it('scrolls the draft when the original scan is scrolled', async () => {
    vi.mocked(getReviewJob).mockResolvedValue(job)
    renderWithProviders(<ReviewRemediateScreen />)
    await screen.findByText('book.pdf')
    const scan = await screen.findByRole('region', { name: 'Original scan' })
    const draft = screen.getByRole('region', { name: 'Draft' })
    Object.defineProperty(scan, 'scrollHeight', { value: 1500, configurable: true })
    Object.defineProperty(scan, 'clientHeight', { value: 500, configurable: true })
    Object.defineProperty(draft, 'scrollHeight', { value: 2500, configurable: true })
    Object.defineProperty(draft, 'clientHeight', { value: 500, configurable: true })
    scan.scrollTop = 500
    fireEvent.scroll(scan)
    expect(draft.scrollTop).toBe(1000)
  })
})

describe('ReviewRemediateScreen header', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    useAuthStore.setState({ status: 'authenticated', role: 'tenant' })
    vi.mocked(getArtifactMarkdown).mockResolvedValue('text')
    vi.mocked(getReviewSummary).mockResolvedValue(summary)
  })

  it('shows the language and the verified state', async () => {
    vi.mocked(getReviewJob).mockResolvedValue({ ...job, status: 'verified', language: 'Tamil', detected_language: '' })
    renderWithProviders(<ReviewRemediateScreen />)
    expect(await screen.findByText('Language: Tamil')).toBeTruthy()
    expect(screen.getByText('Verified and saved to Library')).toBeTruthy()
  })

  it('replaces Verify & publish with a disabled Published button once verified', async () => {
    vi.mocked(getReviewJob).mockResolvedValue({ ...job, status: 'verified' })
    renderWithProviders(<ReviewRemediateScreen />)
    expect(await screen.findByRole('button', { name: 'Published' })).toBeDisabled()
    expect(screen.queryByRole('button', { name: 'Verify & publish' })).toBeNull()
  })

  it('shows the flag text after the reason', async () => {
    vi.mocked(getReviewJob).mockResolvedValue(job)
    vi.mocked(getReviewSummary).mockResolvedValue({
      ...summary,
      flagged_items: [{ id: 'f1', page: 1, type: 'paragraph', text: 'cut off', reason: 'Incomplete text', needs_check: true }],
    })
    vi.mocked(getArtifactMarkdown).mockResolvedValue('<!-- page 1 -->\n\nBody')
    renderWithProviders(<ReviewRemediateScreen />)
    expect(await screen.findByText('Incomplete text: cut off')).toBeTruthy()
  })

  it('lists a flag that needs no check in a closed list without counting its page', async () => {
    vi.mocked(getReviewJob).mockResolvedValue(job)
    vi.mocked(getReviewSummary).mockResolvedValue({
      ...summary,
      flagged_items: [{ id: 'f1', page: 1, type: 'removed_text', text: '12', reason: 'Page number', needs_check: false }],
    })
    vi.mocked(getArtifactMarkdown).mockResolvedValue('<!-- page 1 -->\n\nBody')
    renderWithProviders(<ReviewRemediateScreen />)
    const removed = await screen.findByRole('button', { name: 'Removed from this page (1)' })
    expect(screen.queryByText('Page number: 12')).toBeNull()
    fireEvent.click(removed)
    expect(await screen.findByText('Page number: 12')).toBeInTheDocument()
    expect(screen.queryByRole('note')).toBeNull()
    expect(screen.queryByRole('button', { name: 'Next flagged page' })).toBeNull()
  })

  it('reopens on the page the volunteer left', async () => {
    saveResumePage('job-1', 1)
    vi.mocked(getReviewJob).mockResolvedValue(job)
    vi.mocked(getArtifactMarkdown).mockResolvedValue('<!-- page 1 -->\n\nFirst body\n\n<!-- page 2 -->\n\nSecond body')
    renderWithProviders(<ReviewRemediateScreen />)
    expect(await screen.findByText(/Second body/)).toBeTruthy()
    expect(screen.queryByText(/First body/)).toBeNull()
  })

  it('forgets only this job once it is published', async () => {
    saveResumePage('job-1', 1)
    saveResumePage('job-2', 1)
    vi.mocked(getReviewJob).mockResolvedValue(job)
    vi.mocked(approveReview).mockResolvedValue()
    renderWithProviders(<ReviewRemediateScreen />)
    fireEvent.click(await screen.findByRole('button', { name: 'Verify & publish' }))
    await waitFor(() => expect(loadResumePage('job-1')).toBe(0))
    expect(loadResumePage('job-2')).toBe(1)
  })
})
