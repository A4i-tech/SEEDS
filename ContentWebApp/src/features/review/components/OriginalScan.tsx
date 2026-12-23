import { Alert, Button, Group, Image, Stack, Text } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toApiState } from '@shared/utils/apiState';
import { useAltRecords } from '../hooks/useAltRecords';
import { useObjectUrl } from '../hooks/useObjectUrl';
import { getArtifactMarkdown, getSourcePage, getSourcePdf, reviewKeys } from '../api/review';
import { figureMarkdown } from '../utils/remediationFigures';
import { PAGE_MARKER, pageContent, splitIntoPages, toPlainText } from '../utils/remediationPages';
import type { FrameSync } from '../hooks/useSyncedScroll';
import { FigureImage } from './FigureBlock';
import { ReviewFrame } from './ReviewFrame';
import { ScanCrop } from './ScanCrop';

function ScanImage({
  jobId,
  pageNum,
  cropping,
  onInsert,
}: {
  jobId: string;
  pageNum: number;
  cropping: boolean;
  onInsert: (markdown: string) => void;
}) {
  const { t } = useTranslation();
  const page = useQuery({ queryKey: reviewKeys.sourcePage(jobId, pageNum), queryFn: () => getSourcePage(jobId, pageNum) });
  const url = useObjectUrl(page.data);
  const state = toApiState(page);
  if (state.status === 'error') return <Alert>{state.error.message}</Alert>;
  if (!url) return <Text c="dimmed">{t('review.scanLoading')}</Text>;
  if (cropping) return <ScanCrop jobId={jobId} pageNum={pageNum} src={url} onInsert={onInsert} />;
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
  const figures = useAltRecords(jobId);
  const pages = useMemo(() => splitIntoPages(raw.data ?? ''), [raw.data]);
  const state = toApiState(raw);
  if (state.status === 'error') return <Alert>{state.error.message}</Alert>;
  if (figures.isError) return <Alert>{figures.error.message}</Alert>;
  if (state.status === 'loading') return <Text c="dimmed">{t('common.loading')}</Text>;
  const blocks = pageContent(pages, pageIndex).replace(PAGE_MARKER, '').trim().split(/\n{2,}/).filter(Boolean);
  return (
    <Stack gap="xs">
      {blocks.map((block, index) => {
        const record = figures.data.find((figure) => block.trim() === `<image id="${figure.id}"/>`);
        const markdown = record ? figureMarkdown(record.image_name, { alt: record.alt_text, label: '' }) : block;
        return (
          <Group key={index} gap="xs" align="flex-start" wrap="nowrap">
            {record ? (
              <FigureImage jobId={jobId} imageName={record.image_name} alt={record.alt_text} />
            ) : (
              <Text flex={1} style={{ whiteSpace: 'pre-wrap' }}>{toPlainText(block)}</Text>
            )}
            <Button variant="subtle" size="compact-sm" onClick={() => onInsert(markdown)}>
              {t('review.blocks.insertBelow')}
            </Button>
          </Group>
        );
      })}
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
}: {
  jobId: string;
  pageIndex: number;
  pageNum: number;
  hasPageImages: boolean;
  sync: FrameSync;
  onInsert: (markdown: string) => void;
}) {
  const { t } = useTranslation();
  const [mode, setMode] = useState<'scan' | 'ocr' | 'crop'>('scan');
  return (
    <Stack gap="xs">
      <Group justify="space-between">
        <Text variant="label">{t('review.scanTitle')}</Text>
        <Group gap="xs">
          {mode !== 'ocr' && hasPageImages && (
            <Button variant="subtle" size="compact-sm" onClick={() => setMode(mode === 'crop' ? 'scan' : 'crop')}>
              {mode === 'crop' ? t('dialog.cancel') : t('review.blocks.addFigure')}
            </Button>
          )}
          <Button variant="subtle" size="compact-sm" onClick={() => setMode(mode === 'ocr' ? 'scan' : 'ocr')}>
            {mode === 'ocr' ? t('review.showScan') : t('review.showOcr')}
          </Button>
        </Group>
      </Group>
      <ReviewFrame label={t('review.scanTitle')} sync={sync}>
        {mode === 'ocr' && <OcrText jobId={jobId} pageIndex={pageIndex} onInsert={onInsert} />}
        {mode !== 'ocr' && hasPageImages && (
          <ScanImage key={pageNum} jobId={jobId} pageNum={pageNum} cropping={mode === 'crop'} onInsert={onInsert} />
        )}
        {mode === 'scan' && !hasPageImages && <ScanPdf jobId={jobId} pageNum={pageNum} />}
      </ReviewFrame>
    </Stack>
  );
}
