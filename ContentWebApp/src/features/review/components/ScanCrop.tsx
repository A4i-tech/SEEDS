import { Alert, Button, Group, Modal, Stack, Text, Textarea } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import ReactCrop, { type Crop } from 'react-image-crop';
import 'react-image-crop/dist/ReactCrop.css';
import { toApiState } from '@shared/utils/apiState';
import { notifyApiError } from '@shared/utils/notifyApiError';
import { getSourcePage, readRegion, reviewKeys, uploadFigure } from '../api/review';
import { useObjectUrl } from '../hooks/useObjectUrl';
import { cropToJpeg } from '../utils/cropImage';

export function ScanCrop({
  jobId,
  pageNum,
  onAdd,
  onInsert,
}: {
  jobId: string;
  pageNum: number;
  onAdd: (imageName: string, alt: string) => void;
  onInsert: (markdown: string) => void;
}) {
  const { t } = useTranslation();
  const page = useQuery({ queryKey: reviewKeys.sourcePage(jobId, pageNum), queryFn: () => getSourcePage(jobId, pageNum) });
  const url = useObjectUrl(page.data);
  const [crop, setCrop] = useState<Crop>();
  const [image, setImage] = useState<HTMLImageElement | null>(null);
  const [open, setOpen] = useState(false);
  const [alt, setAlt] = useState('');
  const [error, setError] = useState('');
  const [pending, setPending] = useState(false);

  const add = async () => {
    if (!crop || !image) return;
    if (!alt.trim()) {
      setError(t('review.blocks.altRequired'));
      return;
    }
    setPending(true);
    try {
      const blob = await cropToJpeg(image, crop);
      const name = await uploadFigure(jobId, pageNum, blob);
      onAdd(name, alt.trim());
      setOpen(false);
      setAlt('');
      setCrop(undefined);
    } catch (err) {
      notifyApiError(err as Error);
    } finally {
      setPending(false);
    }
  };

  const readText = async () => {
    if (!crop || !image) return;
    setPending(true);
    try {
      const blob = await cropToJpeg(image, crop);
      const markdown = await readRegion(jobId, blob);
      onInsert(markdown);
      setCrop(undefined);
    } catch (err) {
      notifyApiError(err as Error);
    } finally {
      setPending(false);
    }
  };

  const state = toApiState(page);
  if (state.status === 'error') return <Alert>{state.error.message}</Alert>;
  if (!url) return <Text c="dimmed">{t('review.scanLoading')}</Text>;

  return (
    <Stack gap="xs">
      <Text size="sm" c="dimmed">{t('review.blocks.drawHint')}</Text>
      <ReactCrop crop={crop} onChange={setCrop}>
        <img src={url} alt={t('review.scanAlt', { page: pageNum })} onLoad={(e) => setImage(e.currentTarget)} />
      </ReactCrop>
      <Group gap="xs">
        <Button variant="default" disabled={!crop} onClick={() => setOpen(true)}>
          {t('review.blocks.addAsFigure')}
        </Button>
        <Button variant="default" disabled={!crop} loading={pending} onClick={readText}>
          {t('review.blocks.readText')}
        </Button>
      </Group>
      <Modal opened={open} onClose={() => setOpen(false)} title={t('review.blocks.addAsFigure')}>
        <Stack gap="md">
          <Textarea label={t('review.figureAlt')} value={alt} onChange={(e) => setAlt(e.currentTarget.value)} autosize minRows={3} />
          {error && <Text c="red" role="alert">{error}</Text>}
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setOpen(false)}>{t('common.dialog.cancel')}</Button>
            <Button loading={pending} onClick={add}>{t('review.blocks.addAsFigure')}</Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}
