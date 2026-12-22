import { useMutation, useQueryClient } from '@tanstack/react-query';
import { notifications } from '@mantine/notifications';
import { useTranslation } from 'react-i18next';
import { useNavigate } from '@tanstack/react-router';
import { createBook, createRemediationJob } from '../api/remediation';
import { useLanguages } from '@shared/hooks/useLanguages';
import { jobKeys } from '@features/jobs/types/job.types';
import { notifyApiError } from '@shared/utils/notifyApiError';

export function useRemediationUpload() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { state: languagesState, options: languageOptions } = useLanguages();
  const languagesError = languagesState.status === 'error' ? languagesState.error.message : '';

  const upload = useMutation({
    mutationFn: ({ file, targetLanguage, subject }: { file: File; targetLanguage: string; subject?: string }) =>
      createRemediationJob(file, targetLanguage, subject),
    onSuccess: (_jobId, { file }) => {
      void queryClient.invalidateQueries({ queryKey: jobKeys.all });
      notifications.show({ message: t('makeAccessible.uploaded', { name: file.name }) });
      void navigate({ to: '/jobs' });
    },
    onError: notifyApiError,
  });

  const uploadBook = useMutation({
    mutationFn: ({ files, title, targetLanguage, subject }: { files: File[]; title: string; targetLanguage: string; subject?: string }) =>
      createBook(files, title, targetLanguage, subject),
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
