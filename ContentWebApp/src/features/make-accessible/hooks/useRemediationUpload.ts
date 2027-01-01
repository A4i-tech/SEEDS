import { useMutation, useQueryClient } from '@tanstack/react-query';
import { notifications } from '@mantine/notifications';
import { useTranslation } from 'react-i18next';
import { useNavigate } from '@tanstack/react-router';
import { createBook, createRemediationJob } from '../api/remediation';
import { useLanguages } from '@shared/hooks/useLanguages';
import { saveCatalogs } from '@features/jobs/api/catalog';
import type { CatalogChapter } from '@features/jobs/types/catalog.types';
import { jobKeys } from '@features/jobs/types/job.types';
import { notifyApiError } from '@shared/utils/notifyApiError';

export function useRemediationUpload() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { state: languagesState, options: languageOptions } = useLanguages();
  const languagesError = languagesState.status === 'error' ? languagesState.error.message : '';

  const upload = useMutation({
    mutationFn: async ({ file, targetLanguage, catalogs = [] }: { file: File; targetLanguage: string; catalogs?: (CatalogChapter | null)[] }) => {
      const jobId = await createRemediationJob(file, targetLanguage);
      await saveCatalogs([jobId], [file], catalogs);
    },
    onSuccess: (_, { file }) => {
      void queryClient.invalidateQueries({ queryKey: jobKeys.all });
      notifications.show({ message: t('makeAccessible.uploaded', { name: file.name }) });
      void navigate({ to: '/jobs' });
    },
    onError: notifyApiError,
  });

  const uploadBook = useMutation({
    mutationFn: async ({ files, title, targetLanguage, catalogs = [] }: { files: File[]; title: string; targetLanguage: string; catalogs?: (CatalogChapter | null)[] }) => {
      const book = await createBook(files, title, targetLanguage);
      await saveCatalogs(book.job_ids, files, catalogs);
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: jobKeys.all });
      void navigate({ to: '/jobs' });
    },
  });

  return {
    languageOptions,
    languagesError,
    upload: upload.mutateAsync,
    isUploading: upload.isPending,
    uploadBook: uploadBook.mutate,
    isUploadingBook: uploadBook.isPending,
    bookError: uploadBook.error?.message,
    resetBookError: uploadBook.reset,
  };
}
