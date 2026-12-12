import { Button, Group, Paper, Stack, Text } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { toApiState } from '@shared/utils/apiState';
import { getAltRecords, reviewKeys, type AltRecord } from '../api/review';
import { FigureImage } from './FigureBlock';

export function FigureTray({
  jobId,
  page,
  placed,
  onAdd,
}: {
  jobId: string;
  page: number;
  placed: Set<string>;
  onAdd: (record: AltRecord) => void;
}) {
  const { t } = useTranslation();
  const records = useQuery({ queryKey: reviewKeys.alt(jobId), queryFn: () => getAltRecords(jobId) });
  const state = toApiState(records);
  if (state.status === 'error') return <Text c="red" role="alert">{state.error.message}</Text>;
  if (state.status !== 'done') return <></>;
  const missing = state.data.filter((record) => record.page === page && !placed.has(record.image_name));
  if (missing.length === 0) return <></>;
  return (
    <Stack gap="xs">
      <Text variant="label">{t('review.blocks.missingFigures')}</Text>
      {missing.map((record) => (
        <Paper key={record.image_name} withBorder p="sm" radius="md">
          <Group wrap="nowrap" gap="md" align="flex-start">
            <FigureImage jobId={jobId} imageName={record.image_name} alt={record.alt_text} />
            <Stack gap="xs" flex={1}>
              <Text size="sm" c="dimmed">{record.alt_text || record.image_name}</Text>
              <Button variant="default" size="compact-sm" onClick={() => onAdd(record)}>
                {t('review.blocks.addToPage')}
              </Button>
            </Stack>
          </Group>
        </Paper>
      ))}
    </Stack>
  );
}
