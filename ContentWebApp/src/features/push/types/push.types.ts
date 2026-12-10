import { z } from 'zod';

export const deviceTypeSchema = z.object({
  device_type: z.string(),
  provider: z.string(),
  accepted_file: z.enum(['text', 'audio']),
});

export const pushStatusSchema = z.enum(['PROCESSING', 'SUCCESS', 'FAILED']);

export const pushReplySchema = z.object({
  source_id: z.string(),
  status: pushStatusSchema,
});

export type DeviceType = z.infer<typeof deviceTypeSchema>;
export type PushStatus = z.infer<typeof pushStatusSchema>;
export type PushReply = z.infer<typeof pushReplySchema>;

export const pushKeys = {
  deviceTypes: ['push', 'device-types'] as const,
  status: (sourceId: string) => ['push', 'status', sourceId] as const,
};
