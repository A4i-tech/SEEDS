import { Alert, Button, Group, Image, Stack, Text } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toApiState } from '@shared/utils/apiState';
import { useObjectUrl } from '../hooks/useObjectUrl';
import { getArtifactMarkdown, getSourcePage, getSourcePdf, reviewKeys } from '../api/review';
import { pageContent, splitIntoPages, toPlainText } from '../utils/remediationPages';
import { joinSegments, leadingPages, splitSegments } from '../utils/remediationFigures';
import type { FrameSync } from '../hooks/useSyncedScroll';
import { ReviewFrame } from './ReviewFrame';
import { ScanCrop } from './ScanCrop';

function ScanImage({ jobId, pageNum }: { jobId: string; pageNum: number }) {
  const { t } = useTranslation();
  const page = useQuery({ queryKey: reviewKeys.sourcePage(jobId, pageNum), queryFn: () => getSourcePage(jobId, pageNum) });
  const url = useObjectUrl(page.data);
  const state = toApiState(page);
  if (state.status === 'error') return <Alert>{state.error.message}</Alert>;
  if (!url) return <Text c="dimmed">{t('review.scanLoading')}</Text>;
  return <Image src={url} alt={t('review.scanAlt', { page: pageNum })} />;
}

function ScanPdf({ jobId, pageNum }: { jobId: string; pageNum: number }) {
  const { t } = useTranslation();
  const pdf = useQuery({ queryKey: reviewKeys.sourcePdf(jobId), queryFn: () => getSourcePdf(jobId) });
  const url = useObjectUrl(pdf.data);
  const state = toApiState(pdf);
  if (state.status === 'error') return <Alert>{state.error.message}</Alert>;
  if (!url) return <Text c="dimmed">{t('review.scanLoading')}</Text>;
  return (
    <Stack gap="xs">
      <Text size="sm" c="dimmed">
        {t('review.noPageImages')}
      </Text>
      <iframe key={pageNum} title={t('review.scanTitle')} src={`${url}#page=${pageNum}&view=Fit`} style={{ width: '100%', minHeight: 520, border: 'none' }} />
    </Stack>
  );
}

function OcrText({ jobId, pageIndex, onInsert }: { jobId: string; pageIndex: number; onInsert: (markdown: string) => void }) {
  const { t } = useTranslation();
  const raw = useQuery({ queryKey: reviewKeys.raw(jobId), queryFn: () => getArtifactMarkdown(jobId, 'raw') });
  const pages = useMemo(() => splitIntoPages(raw.data ?? ''), [raw.data]);
  const state = toApiState(raw);
  if (state.status === 'error') return <Alert>{state.error.message}</Alert>;
  if (state.status === 'loading') return <Text c="dimmed">{t('common.loading')}</Text>;
  const segments = splitSegments(pageContent(pages, pageIndex));
  const blocks = segments.slice(leadingPages(segments).length);
  return (
    <Stack gap="xs">
      {blocks.map((segment, index) => (
        <Group key={index} gap="xs" align="flex-start" wrap="nowrap">
          <Text flex={1} style={{ whiteSpace: 'pre-wrap' }}>{toPlainText(joinSegments([segment]))}</Text>
          <Button variant="subtle" size="compact-sm" onClick={() => onInsert(joinSegments([segment]))}>
            {t('review.blocks.insertBelow')}
          </Button>
        </Group>
      ))}
    </Stack>
  );
}

export function OriginalScan({
  jobId,
  pageIndex,
  pageNum,
  hasPageImages,
  sync,
  onInsert,
  onAdd,
}: {
  jobId: string;
  pageIndex: number;
  pageNum: number;
  hasPageImages: boolean;
  sync: FrameSync;
  onInsert: (markdown: string) => void;
  onAdd: (imageName: string, alt: string) => void;
}) {
  const { t } = useTranslation();
  const [showOcr, setShowOcr] = useState(false);
  const [addFigure, setAddFigure] = useState(false);
  return (
    <Stack gap="xs">
      <Group justify="space-between">
        <Text variant="label">{t('review.scanTitle')}</Text>
        <Group gap="xs">
          {!showOcr && hasPageImages && (
            <Button variant="subtle" size="compact-sm" onClick={() => setAddFigure(!addFigure)}>
              {addFigure ? t('common.dialog.cancel') : t('review.blocks.addFigure')}
            </Button>
          )}
          <Button variant="subtle" size="compact-sm" onClick={() => setShowOcr(!showOcr)}>
            {showOcr ? t('review.showScan') : t('review.showOcr')}
          </Button>
        </Group>
      </Group>
      <ReviewFrame label={t('review.scanTitle')} sync={sync}>
        {showOcr && <OcrText jobId={jobId} pageIndex={pageIndex} onInsert={onInsert} />}
        {!showOcr && hasPageImages && addFigure && (
          <ScanCrop jobId={jobId} pageNum={pageNum} onAdd={onAdd} onInsert={onInsert} />
        )}
        {!showOcr && hasPageImages && !addFigure && <ScanImage jobId={jobId} pageNum={pageNum} />}
        {!showOcr && !hasPageImages && <ScanPdf jobId={jobId} pageNum={pageNum} />}
      </ReviewFrame>
    </Stack>
  );
}
