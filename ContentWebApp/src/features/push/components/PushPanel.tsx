import { Alert, Button, Group, Select, Stack, Text, TextInput } from '@mantine/core';
import { useForm } from '@mantine/form';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { z } from 'zod';
import type { AudioContentItem } from '@features/library/types/content.types';
import { toApiState } from '@shared/utils/apiState';
import { zodValidate } from '@shared/utils/schema';
import { useDeviceTypes, usePushStatus, usePushToDevice } from '../hooks/usePush';
import type { DeviceType, PushReply } from '../types/push.types';

const pushSchema = z.object({
  device_type: z.string().min(1, 'validation.required'),
  device_id: z.string().trim().min(1, 'validation.required'),
});

function PushResult({ reply }: { reply: PushReply }) {
  const { t } = useTranslation();
  const status = usePushStatus(reply);
  return <Text>{t('push.status', { status: status.data.status })}</Text>;
}

function PushForm({ item, devices }: { item: AudioContentItem; devices: DeviceType[] }) {
  const { t } = useTranslation();
  const push = usePushToDevice();
  const [key, setKey] = useState(() => crypto.randomUUID());
  const form = useForm({ initialValues: { device_type: '', device_id: '' }, validate: zodValidate(pushSchema) });

  const fileKind = item.file_url.toLowerCase().endsWith('.txt') ? 'text' : 'audio';
  const options = devices
    .filter((device) => device.accepted_file === fileKind)
    .map((device) => ({ value: device.device_type, label: device.device_type }));
  if (options.length === 0) return <Text c="dimmed">{t('push.noDevices')}</Text>;

  return (
    <Stack gap="xs">
      <form
        onSubmit={form.onSubmit((values) =>
          push.mutate(
            { content_id: item.id, ...values, idempotency_key: key },
            { onSuccess: () => setKey(crypto.randomUUID()) },
          ),
        )}
      >
        <Group align="flex-end" gap="md">
          <Select label={t('push.deviceType')} data={options} {...form.getInputProps('device_type')} />
          <TextInput label={t('push.deviceId')} {...form.getInputProps('device_id')} />
          <Button type="submit" loading={push.isPending}>
            {t('push.push')}
          </Button>
        </Group>
      </form>
      {push.data && <PushResult reply={push.data} />}
    </Stack>
  );
}

export function PushPanel({ item }: { item: AudioContentItem }) {
  const { t } = useTranslation();
  const devices = toApiState(useDeviceTypes());

  return (
    <Stack gap="xs">
      <Text variant="label">{t('push.title')}</Text>
      {!(item.is_processed && item.file_url !== '') && <Text c="dimmed">{t('push.notReady')}</Text>}
      {item.is_processed && item.file_url !== '' && devices.status === 'loading' && (
        <Text c="dimmed">{t('common.loading')}</Text>
      )}
      {devices.status === 'error' && <Alert>{devices.error.message}</Alert>}
      {item.is_processed && item.file_url !== '' && devices.status === 'done' && (
        <PushForm item={item} devices={devices.data} />
      )}
    </Stack>
  );
}
