import { z } from 'zod';
import { apiClient } from '@shared/services/apiClient';
import { deviceTypeSchema, pushReplySchema } from '../types/push.types';

export async function getDeviceTypes() {
  const { data } = await apiClient.get('/devices/push/integrations');
  return z.array(deviceTypeSchema).parse(data);
}

export async function pushToDevice(input: { content_id: string; device_id: string; device_type: string }) {
  const { data } = await apiClient.post('/devices/push', input, {
    headers: { 'Idempotency-Key': crypto.randomUUID() },
  });
  return pushReplySchema.parse(data);
}

export async function getPushStatus(sourceId: string) {
  const { data } = await apiClient.get(`/devices/push/${encodeURIComponent(sourceId)}/status`);
  return pushReplySchema.parse(data);
}
