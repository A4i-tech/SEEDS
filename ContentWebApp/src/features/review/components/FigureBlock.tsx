import { Button, Group, Image, Loader, Paper, Stack, Text, Textarea, TextInput } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { toApiState } from '@shared/utils/apiState';
import { getRemediationImage, reviewKeys } from '../api/review';
import { useObjectUrl } from '../hooks/useObjectUrl';
import type { Figure } from '../utils/remediationFigures';

export function FigureImage({ jobId, imageName, alt }: { jobId: string; imageName: string; alt: string }) {
  const image = useQuery({
    queryKey: reviewKeys.image(jobId, imageName),
    queryFn: () => getRemediationImage(jobId, imageName),
  });
  const url = useObjectUrl(image.data);
  const imageState = toApiState(image);
  if (imageState.status === 'error') return <Text c="red" role="alert">{imageState.error.message}</Text>;
  if (!url) return <Loader size="sm" />;
  return <Image src={url} alt={alt} radius="sm" maw={360} />;
}

export function FigureBlock({
  jobId,
  imageName,
  figure,
  onChange,
  onRemove,
}: {
  jobId: string;
  imageName: string;
  figure: Figure;
  onChange: (figure: Figure) => void;
  onRemove: () => void;
}) {
  const { t } = useTranslation();
  return (
    <Paper withBorder p="sm" radius="md">
      <Stack gap="xs">
        <Group justify="flex-end">
          <Button variant="subtle" size="compact-sm" onClick={onRemove}>
            {t('review.blocks.remove')}
          </Button>
        </Group>
        <FigureImage jobId={jobId} imageName={imageName} alt={figure.alt} />
        <TextInput label={t('review.figureLabel')} value={figure.label} onChange={(e) => onChange({ ...figure, label: e.currentTarget.value })} />
        <Textarea
          label={t('review.figureAlt')}
          error={!figure.alt.trim() && t('review.blocks.altRequired')}
          autosize
          minRows={3}
          value={figure.alt}
          onChange={(e) => onChange({ ...figure, alt: e.currentTarget.value })}
        />
      </Stack>
    </Paper>
  );
}
