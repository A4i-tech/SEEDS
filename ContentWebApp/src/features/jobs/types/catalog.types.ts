import { z } from 'zod';
import { remediationStatusSchema } from './job.types';
import { text } from '@shared/utils/schema';

export const boardSchema = z.object({ code: z.string(), name: z.string(), state: z.string().nullable() });

export const catalogBookSchema = z.object({
  board_code: z.string(),
  class: z.number(),
  subject: z.string(),
  medium: z.string(),
  title: z.string(),
  edition: z.string(),
});

export const catalogListSchema = z.object({ number: z.number(), title: z.string() });

export const catalogChapterSchema = z.object({
  board_code: z.string(),
  board_name: z.string(),
  state: z.string().nullable(),
  class: z.number(),
  subject: z.string(),
  medium: z.string(),
  book_title: z.string(),
  edition: z.string(),
  number: z.number(),
  title: z.string(),
});

export type CatalogChapter = z.infer<typeof catalogChapterSchema>;

export const jobCatalogSchema = z.object({
  source_name: z.string(),
  status: remediationStatusSchema,
  catalog: catalogChapterSchema.nullable(),
});

export type JobCatalog = z.infer<typeof jobCatalogSchema>;

export const alternativesSchema = z.object({
  items: z.array(
    z.object({
      job_id: z.string(),
      title: text,
      source_name: z.string(),
      status: remediationStatusSchema,
      verified_at: text,
      chosen: z.boolean(),
    }),
  ),
});

export const compareSchema = z.object({
  blocks: z.array(
    z.object({
      op: z.enum(['equal', 'replace', 'delete', 'insert']),
      left: z.array(z.string()),
      right: z.array(z.string()),
    }),
  ),
});
