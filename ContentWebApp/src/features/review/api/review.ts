import { z } from 'zod';
import { LONG_TIMEOUT_MS, apiClient } from '@shared/services/apiClient';
import { text } from '@shared/utils/schema';
import { remediationJobSchema } from '@features/jobs/types/job.types';
import { contentUpdateSchema } from '@features/library/types/content.types';
import type { ContentUpdate } from '@features/library/types/content.types';

export async function getArtifactMarkdown(jobId: string, name: 'raw' | 'corrected'): Promise<string> {
  const { data } = await apiClient.get<string>(
    `/textbook-remediation/jobs/${encodeURIComponent(jobId)}/artifacts/${name}`,
  );
  return z.string().parse(data);
}

const altRecordSchema = z.object({
  id: text,
  page: z.number(),
  image_name: text,
  alt_text: text,
});

export type AltRecord = z.infer<typeof altRecordSchema>;

export async function getAltRecords(jobId: string): Promise<AltRecord[]> {
  const { data } = await apiClient.get<string>(
    `/textbook-remediation/jobs/${encodeURIComponent(jobId)}/artifacts/alt`,
  );
  return z.array(altRecordSchema).parse(data.split('\n').filter(Boolean).map((line) => JSON.parse(line)));
}

export async function saveReviewDraft(jobId: string, draftMd: string): Promise<void> {
  await apiClient.put(`/textbook-remediation/jobs/${encodeURIComponent(jobId)}/draft`, { draft_md: draftMd });
}

export async function approveReview(jobId: string, title = ''): Promise<void> {
  await apiClient.post(`/textbook-remediation/jobs/${encodeURIComponent(jobId)}/verify`, { title }, { timeoutMs: LONG_TIMEOUT_MS });
}

export async function getRemediationImage(jobId: string, imageName: string): Promise<string> {
  const blob = await apiClient.getBlob(
    `/textbook-remediation/jobs/${encodeURIComponent(jobId)}/images/${encodeURIComponent(imageName)}`,
  );
  return URL.createObjectURL(blob);
}

const imageUploadResponseSchema = z.object({ image_name: z.string() });

export async function uploadFigure(jobId: string, page: number, blob: Blob): Promise<string> {
  const body = new FormData();
  body.append('file', blob, 'figure.jpg');
  body.append('page', String(page));
  const data = await apiClient.postForm(
    `/textbook-remediation/jobs/${encodeURIComponent(jobId)}/images`,
    body,
    { timeoutMs: LONG_TIMEOUT_MS },
  );
  return imageUploadResponseSchema.parse(data).image_name;
}

const ocrRegionResponseSchema = z.object({ markdown: z.string() });

export async function readRegion(jobId: string, blob: Blob): Promise<string> {
  const body = new FormData();
  body.append('file', blob, 'region.jpg');
  const data = await apiClient.postForm(
    `/textbook-remediation/jobs/${encodeURIComponent(jobId)}/ocr-region`,
    body,
    { timeoutMs: LONG_TIMEOUT_MS },
  );
  return ocrRegionResponseSchema.parse(data).markdown;
}

export function getSourcePage(jobId: string, pageNum: number): Promise<Blob> {
  return apiClient.getBlob(
    `/textbook-remediation/jobs/${encodeURIComponent(jobId)}/pages/${encodeURIComponent(pageNum)}`,
  );
}

export function getSourcePdf(jobId: string): Promise<Blob> {
  return apiClient.getBlob(`/textbook-remediation/jobs/${encodeURIComponent(jobId)}/artifacts/source`);
}

export async function getReviewJob(jobId: string) {
  const { data } = await apiClient.get(`/textbook-remediation/jobs/${encodeURIComponent(jobId)}`);
  return remediationJobSchema.parse(data);
}

const flaggedItemSchema = z.object({
  id: z.string(),
  page: z.number(),
  type: z.string(),
  text: z.string(),
  reason: z.string(),
  needs_check: z.boolean(),
});

const diagramSchema = z.object({
  id: z.string(),
  page: z.number(),
  image_name: z.string(),
  alt_text: z.string(),
  status: z.string(),
  needs_check: z.boolean(),
});

const reviewSummarySchema = z.object({
  job_id: z.string(),
  status: z.string(),
  total_pages: z.number(),
  diagrams_described_count: z.number(),
  tables_fixed_count: z.number(),
  flagged_items_count: z.number(),
  diagrams: z.array(diagramSchema),
  tables: z.array(z.record(z.string(), z.unknown())),
  flagged_items: z.array(flaggedItemSchema),
});

export async function getReviewSummary(jobId: string) {
  const { data } = await apiClient.get(
    `/textbook-remediation/jobs/${encodeURIComponent(jobId)}/review-summary`,
  );
  return reviewSummarySchema.parse(data);
}

export async function updateReviewContent(
  id: string,
  patch: Partial<Pick<ContentUpdate, 'description'>>,
): Promise<void> {
  const parsed = contentUpdateSchema.parse({ id, description: patch.description });
  await apiClient.patch(`/content/${encodeURIComponent(id)}`, parsed);
}

export const reviewKeys = {
  all: ['review'] as const,
  job: (jobId: string) => ['review', jobId] as const,
  raw: (jobId: string) => ['review', jobId, 'raw'] as const,
  corrected: (jobId: string) => ['review', jobId, 'corrected'] as const,
  detail: (jobId: string) => ['review', jobId, 'job'] as const,
  summary: (jobId: string) => ['review', jobId, 'summary'] as const,
  audio: (id: string) => ['review', 'audio', id] as const,
  quiz: (id: string) => ['review', 'quiz', id] as const,
  queue: ['review', 'queue'] as const,
  image: (jobId: string, imageName: string) => ['review', jobId, 'image', imageName] as const,
  alt: (jobId: string) => ['review', jobId, 'alt'] as const,
  sourcePage: (jobId: string, pageNum: number) => ['review', jobId, 'source-page', pageNum] as const,
  sourcePdf: (jobId: string) => ['review', jobId, 'source-pdf'] as const,
};
