import { z } from 'zod';
import { notifications } from '@mantine/notifications';
import i18n from '@shared/i18n';
import { apiClient } from '@shared/services/apiClient';
import {
  alternativesSchema,
  boardSchema,
  catalogBookSchema,
  catalogListSchema,
  compareSchema,
  jobCatalogSchema,
  type CatalogChapter,
} from '../types/catalog.types';

const jobPath = (jobId: string) => `/textbook-remediation/jobs/${encodeURIComponent(jobId)}`;

async function getCatalog<T extends z.ZodType>(name: string, item: T, params: Record<string, string | number> = {}) {
  const { data } = await apiClient.get(`/textbook-remediation/catalog/${name}`, { params });
  return z.object({ data: z.array(item) }).parse(data).data;
}

export const getBoards = () => getCatalog('boards', boardSchema);

export const getCatalogBooks = (board: string) => getCatalog('books', catalogBookSchema, { board });

export const getCatalogChapters = (params: { board: string; class: number; subject: string; medium: string }) =>
  getCatalog('chapters', catalogListSchema, params);

export async function getJobCatalog(jobId: string) {
  const { data } = await apiClient.get(jobPath(jobId));
  return jobCatalogSchema.parse(data);
}

export async function putJobCatalog({ jobId, catalog }: { jobId: string; catalog: CatalogChapter }) {
  await apiClient.put(`${jobPath(jobId)}/catalog`, catalog);
}

// The upload already succeeded, so a failed mapping only warns.
export async function saveCatalogs(jobIds: string[], files: File[], catalogs: (CatalogChapter | null)[]) {
  const results = await Promise.allSettled(
    jobIds.map(async (jobId, index) => {
      const catalog = catalogs[index];
      if (catalog) await putJobCatalog({ jobId, catalog });
    }),
  );
  const names = files.filter((_, index) => results[index]?.status === 'rejected').map((file) => file.name);
  if (names.length > 0) {
    notifications.show({ color: 'red', message: i18n.t('chapters.saveFailed', { names: names.join(', ') }) });
  }
}

export async function chooseJob(jobId: string) {
  await apiClient.post(`${jobPath(jobId)}/catalog/choose`);
}

export async function getAlternatives(jobId: string) {
  const { data } = await apiClient.get(`${jobPath(jobId)}/alternatives`);
  return alternativesSchema.parse(data).items;
}

export async function compareJobs(jobId: string, other: string) {
  const { data } = await apiClient.get(`${jobPath(jobId)}/compare`, { params: { other } });
  return compareSchema.parse(data).blocks;
}
