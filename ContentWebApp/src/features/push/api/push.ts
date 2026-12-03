import { z } from 'zod';
import { LONG_TIMEOUT_MS, apiClient } from '@shared/services/apiClient';
import { deviceTypeSchema, pushReplySchema } from '../types/push.types';

export async function getDeviceTypes() {
  const { data } = await apiClient.get('/devices/push/integrations');
  return z.array(deviceTypeSchema).parse(data);
}

export async function pushToDevice({
  idempotency_key,
  ...body
}: {
  content_id: string;
  device_id: string;
  device_type: string;
  idempotency_key: string;
}) {
  const { data } = await apiClient.post('/devices/push', body, {
    headers: { 'Idempotency-Key': idempotency_key },
    timeoutMs: LONG_TIMEOUT_MS,
  });
  return pushReplySchema.parse(data);
}

export async function getPushStatus(sourceId: string) {
  const { data } = await apiClient.get(`/devices/push/${encodeURIComponent(sourceId)}/status`);
  return pushReplySchema.parse(data);
}
