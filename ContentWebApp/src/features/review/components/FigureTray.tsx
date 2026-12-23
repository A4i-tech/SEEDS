import { Button, Group, Paper, Stack, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import { useAltRecords } from '../hooks/useAltRecords';
import { figureMarkdown, placedFigures } from '../utils/remediationFigures';
import { FigureImage } from './FigureBlock';

export function FigureTray({
  jobId,
  page,
  markdown,
  onInsert,
}: {
  jobId: string;
  page: number;
  markdown: string;
  onInsert: (markdown: string) => void;
}) {
  const { t } = useTranslation();
  const records = useAltRecords(jobId);
  if (records.isError) return <Text c="red" role="alert">{records.error.message}</Text>;
  const placed = placedFigures(markdown);
  const missing = records.data.filter((record) => record.page === page && !placed.has(record.image_name));
  return missing.length > 0 && (
    <Stack gap="xs">
      <Text variant="label">{t('review.blocks.missingFigures')}</Text>
      {missing.map((record) => (
        <Paper key={record.image_name} withBorder p="sm" radius="md">
          <Group wrap="nowrap" gap="md" align="flex-start">
            <FigureImage jobId={jobId} imageName={record.image_name} alt={record.alt_text} />
            <Stack gap="xs" flex={1}>
              <Text size="sm" c="dimmed">{record.alt_text || record.image_name}</Text>
              <Button
                variant="default"
                size="compact-sm"
                onClick={() => onInsert(figureMarkdown(record.image_name, { alt: record.alt_text, label: '' }))}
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
