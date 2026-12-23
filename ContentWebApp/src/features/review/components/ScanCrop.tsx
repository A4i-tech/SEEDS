import { Button, Group, Modal, Stack, Text, Textarea } from '@mantine/core';
import { useMutation } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import ReactCrop, { type Crop } from 'react-image-crop';
import 'react-image-crop/dist/ReactCrop.css';
import { notifyApiError } from '@shared/utils/notifyApiError';
import { readRegion, uploadFigure } from '../api/review';
import { cropToJpeg } from '../utils/cropImage';
import { figureMarkdown } from '../utils/remediationFigures';

export function ScanCrop({
  jobId,
  pageNum,
  src,
  onInsert,
}: {
  jobId: string;
  pageNum: number;
  src: string;
  onInsert: (markdown: string) => void;
}) {
  const { t } = useTranslation();
  const image = useRef<HTMLImageElement>(null);
  const [crop, setCrop] = useState<Crop>();
  const [open, setOpen] = useState(false);
  const [alt, setAlt] = useState('');
  const region = () => cropToJpeg(image.current!, crop!);
  const addFigure = useMutation({
    mutationFn: async () => uploadFigure(jobId, pageNum, await region()),
    onError: notifyApiError,
  });
  const readText = useMutation({
    mutationFn: async () => readRegion(jobId, await region()),
    onError: notifyApiError,
  });
  const drawn = Boolean(crop?.width && crop.height);
  const insert = (markdown: string) => {
    onInsert(markdown);
    setCrop(undefined);
  };

  return (
    <Stack gap="xs">
      <Text size="sm" c="dimmed">{t('review.blocks.drawHint')}</Text>
      <ReactCrop crop={crop} onChange={setCrop}>
        <img ref={image} src={src} alt={t('review.scanAlt', { page: pageNum })} />
      </ReactCrop>
      <Group gap="xs">
        <Button variant="default" disabled={!drawn || readText.isPending} onClick={() => setOpen(true)}>
          {t('review.blocks.addAsFigure')}
        </Button>
        <Button
          variant="default"
          disabled={!drawn}
          loading={readText.isPending}
          onClick={() => readText.mutate(undefined, { onSuccess: insert })}
        >
          {t('review.blocks.readText')}
        </Button>
      </Group>
      <Modal opened={open} onClose={() => setOpen(false)} title={t('review.blocks.addAsFigure')}>
        <Stack gap="md">
          <Textarea label={t('review.figureAlt')} value={alt} onChange={(e) => setAlt(e.currentTarget.value)} autosize minRows={3} required />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setOpen(false)}>{t('dialog.cancel')}</Button>
            <Button
              disabled={!alt.trim()}
              loading={addFigure.isPending}
              onClick={() =>
                addFigure.mutate(undefined, {
                  onSuccess: (name) => {
                    insert(figureMarkdown(name, { alt, label: '' }));
                    setOpen(false);
                    setAlt('');
                  },
                })
              }
            >
              {t('review.blocks.addAsFigure')}
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}
