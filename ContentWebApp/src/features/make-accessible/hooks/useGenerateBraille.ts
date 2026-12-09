import { useMutation, useQueryClient } from '@tanstack/react-query';
import { notifications } from '@mantine/notifications';
import { useTranslation } from 'react-i18next';
import { jobKeys } from '@features/jobs/types/job.types';
import { notifyApiError } from '@shared/utils/notifyApiError';
import { generateBraille } from '../api/remediation';

export function useGenerateBraille(jobId: string) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => generateBraille(jobId),
    onSuccess: (job) => {
      queryClient.setQueryData(jobKeys.remediationDetail(jobId), job);
      void queryClient.invalidateQueries({ queryKey: jobKeys.all });
      const warnings = job.counts.braille_warnings;
      notifications.show({ message: warnings ? t('makeAccessible.brailleReview', { count: warnings }) : t('makeAccessible.brailleReady') });
    },
    onError: notifyApiError,
  });
}
