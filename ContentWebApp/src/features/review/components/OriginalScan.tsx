import { Alert, Box, Button, Group, Image, Stack, Text } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import { useId, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toApiState } from '@shared/utils/apiState';
import { useObjectUrl } from '../hooks/useObjectUrl';
import { getArtifactMarkdown, getSourcePage, getSourcePdf, reviewKeys, type Diagram } from '../api/review';
import { diagramMarkdown, parseFigure } from '../utils/remediationFigures';
import { splitBlocks, splitIntoPages } from '../utils/remediationPages';
import type { FrameSync } from '../hooks/useSyncedScroll';
import { FigureImage } from './FigureBlock';
import { ReviewFrame } from './ReviewFrame';
import type { InsertMarkdown } from './MarkdownEditor';

const IMAGE_MARKER = /<image\s+id\s*=\s*["']?([^"'\s/>]+)["']?\s*\/?>(?:\s*<\/image>)?/g;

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

function OcrText({
  jobId,
  pageNum,
  figures,
  onInsert,
}: {
  jobId: string;
  pageNum: number;
  figures: Diagram[];
  onInsert?: InsertMarkdown;
}) {
  const { t } = useTranslation();
  const id = useId();
  const raw = useQuery({ queryKey: reviewKeys.raw(jobId), queryFn: () => getArtifactMarkdown(jobId, 'raw') });
  const pages = useMemo(() => splitIntoPages(raw.data ?? ''), [raw.data]);
  const state = toApiState(raw);
  if (state.status === 'error') return <Alert>{state.error.message}</Alert>;
  if (state.status === 'loading') return <Text c="dimmed">{t('common.loading')}</Text>;
  const blocks = splitBlocks(pages.find((page) => page.pageNum === pageNum)?.content ?? '')
    .map((block) =>
      block
        .replace(IMAGE_MARKER, (_, figureId) => {
          const figure = figures.find((diagram) => diagram.id === figureId && diagram.image_name);
          return figure ? diagramMarkdown(figure) : '';
        })
        .trim(),
    )
    .filter(Boolean);
  if (blocks.length === 0) return <Text c="dimmed">{t('review.blocks.noOcrText')}</Text>;
  return (
    <Stack gap="xs" pr="sm">
      {blocks.map((markdown, index) => {
        const figure = parseFigure(markdown);
        return (
          <Group key={index} gap="xs" align="flex-start" wrap="nowrap">
            <Box id={`${id}${index}`} flex={1} style={{ whiteSpace: 'pre-wrap' }}>
              {figure ? <FigureImage jobId={jobId} imageName={figure.imageName} alt={figure.alt} /> : markdown}
            </Box>
            <Button
              variant="subtle"
              size="compact-sm"
              disabled={!onInsert}
              aria-describedby={`${id}${index}`}
              onClick={() => onInsert?.(markdown)}
            >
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
  pageNum,
  figures,
  hasPageImages,
  sync,
  onInsert,
}: {
  jobId: string;
  pageNum: number;
  figures: Diagram[];
  hasPageImages: boolean;
  sync: FrameSync;
  onInsert?: InsertMarkdown;
}) {
  const { t } = useTranslation();
  const [showOcr, setShowOcr] = useState(false);
  return (
    <Stack gap="xs">
      <Group justify="space-between">
        <Text variant="label">{t('review.scanTitle')}</Text>
        <Button variant="subtle" size="compact-sm" onClick={() => setShowOcr(!showOcr)}>
          {showOcr ? t('review.showScan') : t('review.showOcr')}
        </Button>
      </Group>
      <ReviewFrame label={t('review.scanTitle')} sync={sync}>
        {showOcr ? (
          <OcrText jobId={jobId} pageNum={pageNum} figures={figures} onInsert={onInsert} />
        ) : hasPageImages ? (
          <ScanImage jobId={jobId} pageNum={pageNum} />
        ) : (
          <ScanPdf jobId={jobId} pageNum={pageNum} />
        )}
      </ReviewFrame>
    </Stack>
  );
}
