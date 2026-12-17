import { Button, Group, Image, Paper, Stack, Text, Textarea, TextInput } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import { useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { toApiState } from '@shared/utils/apiState';
import { getRemediationImage, reviewKeys } from '../api/review';
import type { Figure } from '../utils/remediationFigures';

export function FigureImage({ jobId, imageName, alt }: { jobId: string; imageName: string; alt: string }) {
  const image = useQuery({
    queryKey: reviewKeys.image(jobId, imageName),
    queryFn: () => getRemediationImage(jobId, imageName),
  });
  useEffect(
    () => () => {
      if (image.data) URL.revokeObjectURL(image.data);
    },
    [image.data],
  );
  const imageState = toApiState(image);
  if (imageState.status === 'error') return <Text c="red" role="alert">{imageState.error.message}</Text>;
  if (imageState.status !== 'done') return <></>;
  return <Image src={imageState.data} alt={alt} radius="sm" maw={360} />;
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
        <Group justify="space-between">
          <Text variant="label">{t('review.chips.figure')}</Text>
          <Button variant="subtle" size="compact-sm" onClick={onRemove}>
            {t('review.blocks.remove')}
          </Button>
        </Group>
        <FigureImage jobId={jobId} imageName={imageName} alt={figure.alt} />
        <TextInput
          label={t('review.figureLabel')}
          defaultValue={figure.label}
          onBlur={(e) => {
            if (e.currentTarget.value !== figure.label) onChange({ ...figure, label: e.currentTarget.value });
          }}
        />
        <Textarea
          label={t('review.figureAlt')}
          autosize
          minRows={3}
          defaultValue={figure.alt}
          onBlur={(e) => {
            if (e.currentTarget.value !== figure.alt) onChange({ ...figure, alt: e.currentTarget.value });
          }}
        />
      </Stack>
    </Paper>
  );
}
