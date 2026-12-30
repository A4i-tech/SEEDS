import { Accordion, Alert, Button, Grid, Group, Pagination, Stack, Text } from '@mantine/core';
import { useState } from 'react';
import { useBlocker, useParams } from '@tanstack/react-router';
import { useTranslation } from 'react-i18next';
import { useResumePage } from '../hooks/useResumePage';
import { useReviewRemediate } from '../hooks/useReviewRemediate';
import { useSyncedScroll } from '../hooks/useSyncedScroll';
import { FigureTray } from '../components/FigureTray';
import { MarkdownEditor, type InsertMarkdown } from '../components/MarkdownEditor';
import { OriginalScan } from '../components/OriginalScan';
import { ReviewFrame } from '../components/ReviewFrame';
import { RunDetails } from '../components/RunDetails';
import { DownloadMenu } from '@shared/components/DownloadMenu';
import { joinPages, splitIntoPages, type RemediationPage } from '../utils/remediationPages';
import { AppBreadcrumbs } from '@shared/components/AppBreadcrumbs';
import { PageTitle } from '@shared/components/PageTitle';
import { StatusBadge } from '@shared/components/StatusBadge';

export function ReviewRemediateScreen() {
  const { t } = useTranslation();
  const { jobId = '' } = useParams({ strict: false });
  const { state, save, approve } = useReviewRemediate(jobId);
  const [draft, setDraft] = useState<{ pages: RemediationPage[]; text: string } | null>(null);
  const [saved, setSaved] = useState('');
  const [insert, setInsert] = useState<InsertMarkdown>();
  const scroll = useSyncedScroll();
  if (!draft && state.status === 'done') {
    const text = state.data.job.draft_remediated_md || state.data.corrected;
    const loaded = splitIntoPages(text);
    setDraft({ pages: loaded.length > 0 ? loaded : [{ pageNum: 1, marker: '', content: '' }], text });
    setSaved(text);
  }
  const pages = draft?.pages ?? [];
  const current = draft?.text ?? '';
  const dirty = current !== saved;
  const [pageIdx, setPageIdx] = useResumePage(jobId, pages.length);
  const pageNum = pages[pageIdx]?.pageNum ?? pageIdx + 1;
  const content = pages[pageIdx]?.content ?? '';
  const insertIntoDraft = approve.isPending ? undefined : insert;

  const editPage = (markdown: string) => {
    const next = pages.map((page, i) => (i === pageIdx ? { ...page, content: markdown } : page));
    setDraft({ pages: next, text: joinPages(next) });
  };

  const goToPage = (idx: number) => {
    setPageIdx(idx);
    scroll.reset();
  };

  const shouldBlock = () => dirty && !approve.isPending;
  useBlocker({ shouldBlockFn: shouldBlock, enableBeforeUnload: shouldBlock });

  const pageIndexFor = (page: number) => Math.max(0, pages.findIndex((p) => p.pageNum === page));
  const flags = state.status === 'done' ? state.data.summary.flagged_items : [];
  const flaggedIdx = [...new Set(flags.filter((flag) => flag.needs_check).map((flag) => pageIndexFor(flag.page)))].sort((a, b) => a - b);
  const pageFlags = flags.filter((flag) => pageIndexFor(flag.page) === pageIdx);
  const pageNotes = pageFlags.filter((flag) => !flag.needs_check);
  const flagText = (flag: (typeof flags)[number]) => (flag.text ? `${flag.reason}: ${flag.text}` : flag.reason);
  const nextFlagged = flaggedIdx.find((idx) => idx > pageIdx) ?? flaggedIdx[0];

  return (
    <Stack gap="md">
      <AppBreadcrumbs crumbs={[{ label: t('review.title'), to: '/review' }, { label: state.status === 'done' ? state.data.job.source_name : t('common.loading') }]} />
      <Group justify="space-between" align="flex-start" wrap="wrap" gap="md">
        <Stack gap="xs">
          <Text variant="eyebrow">{t('review.remediateEyebrow')}</Text>
          <PageTitle title={t('review.remediateTitle')} />
          <Text c="dimmed">{t('review.remediateHint')}</Text>
          {state.status === 'done' && (
            <Group gap="md">
              <Text size="sm">
                {t('review.language', { language: state.data.job.detected_language || state.data.job.language })}
              </Text>
              {state.data.job.status === 'verified' && <StatusBadge tone="done" label={t('review.verifiedSaved')} />}
            </Group>
          )}
        </Stack>
        {state.status === 'done' && (
          <Group gap="md">
            <DownloadMenu job={state.data.job} />
            <Button
              variant="outline"
              loading={save.isPending}
              disabled={!dirty || approve.isPending}
              onClick={() => save.mutate(current, { onSuccess: () => setSaved(current) })}
            >
              {t('review.saveDraft')}
            </Button>
            {state.data.job.status === 'verified' ? (
              <Button disabled>{t('review.published')}</Button>
            ) : (
              <Button
                loading={approve.isPending}
                disabled={save.isPending}
                onClick={() =>
                  approve.mutate({
                    title: state.data.job.source_name.replace(/\.pdf$/i, ' (Accessible)'),
                    draft: dirty ? current : null,
                  })
                }
              >
                {t('review.verifyPublish')}
              </Button>
            )}
          </Group>
        )}
      </Group>
      {state.status === 'loading' && <Text c="dimmed">{t('common.loading')}</Text>}
      {state.status === 'error' && <Alert>{state.error.message}</Alert>}
      {state.status === 'done' && (
        <>
          <RunDetails models={state.data.job.models} metrics={state.data.job.metrics} />

          <Grid>
            <Grid.Col span={{ base: 12, md: 6 }}>
              <OriginalScan
                jobId={jobId}
                pageNum={pageNum}
                figures={state.data.summary.diagrams}
                hasPageImages={state.data.job.source_page_count > 0}
                sync={scroll.frame(0)}
                onInsert={insertIntoDraft}
              />
            </Grid.Col>
            <Grid.Col span={{ base: 12, md: 6 }}>
              <Stack gap="xs" inert={approve.isPending}>
                <Group justify="space-between">
                  <Text variant="label">{t('review.draft')}</Text>
                  {nextFlagged !== undefined && (
                    <Group gap="xs">
                      <Text size="sm">{t('review.pagesNeedCheck', { count: flaggedIdx.length })}</Text>
                      <Button variant="subtle" size="compact-sm" onClick={() => goToPage(nextFlagged)}>
                        {t('review.nextFlagged')}
                      </Button>
                    </Group>
                  )}
                </Group>
                <ReviewFrame label={t('review.draft')} sync={scroll.frame(1)}>
                  <Stack gap="md">
                    {pageFlags.filter((flag) => flag.needs_check).map((flag) => (
                      <Alert key={flag.id} role="note">
                        {flagText(flag)}
                      </Alert>
                    ))}
                    {pageNotes.length > 0 && (
                      <Accordion key={`notes-${pageIdx}`} variant="contained" radius="md">
                        <Accordion.Item value="removed">
                          <Accordion.Control>{t('review.removedFromPage', { count: pageNotes.length })}</Accordion.Control>
                          <Accordion.Panel>
                            {pageNotes.map((flag) => (
                              <Text key={flag.id} size="sm">
                                {flagText(flag)}
                              </Text>
                            ))}
                          </Accordion.Panel>
                        </Accordion.Item>
                      </Accordion>
                    )}
                    <MarkdownEditor
                      key={pageIdx}
                      jobId={jobId}
                      value={content}
                      ariaLabel={t('review.draft')}
                      onChange={editPage}
                      onReady={(next) => setInsert(() => next)}
                    />
                    {state.data.summary.incomplete && <Alert color="yellow">{t('review.blocks.incompleteFigures')}</Alert>}
                    <FigureTray
                      jobId={jobId}
                      page={pageNum}
                      markdown={current}
                      figures={state.data.summary.diagrams}
                      onInsert={insertIntoDraft}
                    />
                  </Stack>
                </ReviewFrame>
              </Stack>
            </Grid.Col>
          </Grid>
          <Pagination total={pages.length} value={pageIdx + 1} onChange={(page) => goToPage(page - 1)} />
        </>
      )}
    </Stack>
  );
}
