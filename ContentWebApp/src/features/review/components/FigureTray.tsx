import { Button, Group, Paper, Stack, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import type { Diagram } from '../api/review';
import { figureMarkdown } from '../utils/remediationFigures';
import { FigureImage } from './FigureBlock';

export function FigureTray({
  jobId,
  page,
  markdown,
  figures,
  onInsert,
}: {
  jobId: string;
  page: number;
  markdown: string;
  figures: Diagram[];
  onInsert: (markdown: string) => void;
}) {
  const { t } = useTranslation();
  const missing = figures.filter((figure) => figure.page === page && !markdown.includes(`](images/${figure.image_name}`));
  return missing.length > 0 && (
    <Stack gap="xs">
      <Text variant="label">{t('review.blocks.missingFigures')}</Text>
      {missing.map((figure) => (
        <Paper key={figure.image_name} withBorder p="sm" radius="md">
          <Group wrap="nowrap" gap="md" align="flex-start">
            <FigureImage jobId={jobId} imageName={figure.image_name} alt={figure.alt_text} />
            <Stack gap="xs" flex={1}>
              <Text size="sm" c="dimmed">{figure.alt_text}</Text>
              <Button
                variant="default"
                size="compact-sm"
                onClick={() => onInsert(figureMarkdown(figure.image_name, { alt: figure.alt_text, label: '' }))}
              >
                {t('review.blocks.addToPage')}
              </Button>
            </Stack>
          </Group>
        </Paper>
      ))}
    </Stack>
  );
}
