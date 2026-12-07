import { z } from 'zod';
import { count, text } from '@shared/utils/schema';

export const remediationStatusSchema = z.enum([
  'pending',
  'running',
  'ready_to_review',
  'in_review',
  'verified',
  'failed',
]);

export const remediationModelsSchema = z.object({
  ocr: text,
  verify: text,
  block_tree: text,
  alt_text: text,
  translation: text,
});

export const remediationMetricsSchema = z.object({
  processed_pages: count,
  diagrams_described: count,
  tables_fixed: count,
  flagged_items_count: count,
});

export const remediationJobSchema = z.object({
  job_id: z.string(),
  source_name: z.string(),
  status: remediationStatusSchema,
  draft_remediated_md: text,
  error: text,
  translation_error: text,
  language: text,
  detected_language: text,
  artifacts: z.record(z.string(), z.string()),
  stage_index: z.number(),
  stage_count: z.number(),
  progress: z.object({ message: text, percent: count }),
  source_page_count: count,
  models: remediationModelsSchema,
  metrics: remediationMetricsSchema,
  created_at: z.string(),
  finished_at: text,
  assigned_to: text,
  book_id: z.string(),
  edit_accuracy: z.number(),
});

export type RemediationJob = z.infer<typeof remediationJobSchema>;

export const bookSchema = z.object({
  book_id: z.string(),
  title: z.string(),
  language: z.string(),
  job_ids: z.array(z.string()),
  created_at: z.string(),
  edit_accuracy: z.number(),
});

export type Book = z.infer<typeof bookSchema>;

export function failureSubtitle(job: RemediationJob): string {
  if (job.status === 'failed') return job.error;
  return job.translation_error;
}


export const REMEDIATION_UI: Record<
  z.infer<typeof remediationStatusSchema>,
  { step: 1 | 2; view: 'running' | 'done' | 'failed'; terminal: boolean }
> = {
  pending: { step: 1, view: 'running', terminal: false },
  running: { step: 1, view: 'running', terminal: false },
  ready_to_review: { step: 2, view: 'done', terminal: true },
  in_review: { step: 2, view: 'done', terminal: true },
  verified: { step: 2, view: 'done', terminal: true },
  failed: { step: 1, view: 'failed', terminal: true },
};

export const remediationKeys = {
  all: ['jobs', 'remediation'] as const,
  detail: (jobId: string) => ['jobs', 'remediation', 'detail', jobId] as const,
};
