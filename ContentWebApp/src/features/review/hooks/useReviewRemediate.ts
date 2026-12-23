import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { notifications } from '@mantine/notifications';
import { useTranslation } from 'react-i18next';
import { useNavigate } from '@tanstack/react-router';
import { useAuthStore } from '@features/auth/store/useAuthStore';
import { combineStates, toApiState } from '@shared/utils/apiState';
import {
  approveReview,
  getArtifactMarkdown,
  getReviewJob,
  getReviewSummary,
  reviewKeys,
  saveReviewDraft,
} from '../api/review';
import { jobKeys } from '@features/jobs/types/job.types';
import { clearResumePage } from '@shared/services/resumePages';
import { notifyApiError } from '@shared/utils/notifyApiError';

export function useReviewRemediate(jobId: string) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const status = useAuthStore((s) => s.status);
  const enabled = status === 'authenticated' && jobId !== '';

  const job = useQuery({ queryKey: reviewKeys.detail(jobId), queryFn: () => getReviewJob(jobId), enabled, gcTime: 0 });
  const summary = useQuery({
    queryKey: reviewKeys.summary(jobId),
    queryFn: () => getReviewSummary(jobId),
    enabled,
  });
  const corrected = useQuery({
    queryKey: reviewKeys.corrected(jobId),
    queryFn: () => getArtifactMarkdown(jobId, 'corrected'),
    enabled,
    gcTime: 0,
  });

  const save = useMutation({
    mutationFn: (draftMd: string) => saveReviewDraft(jobId, draftMd),
    onSuccess: () => {
      notifications.show({ message: t('review.saved') });
      void queryClient.invalidateQueries({ queryKey: reviewKeys.job(jobId) });
    },
    onError: notifyApiError,
  });

  const approve = useMutation({
    mutationFn: async ({ title, draft }: { title: string; draft: string | null }) => {
      if (draft !== null) await saveReviewDraft(jobId, draft);
      await approveReview(jobId, title);
    },
    onSuccess: () => {
      notifications.show({ message: t('review.approved') });
      clearResumePage(jobId);
      void queryClient.invalidateQueries({ queryKey: jobKeys.all });
      void queryClient.invalidateQueries({ queryKey: reviewKeys.queue });
      void navigate({ to: `/review/approved`, state: { title: job.data?.source_name ?? jobId } });
    },
    onError: notifyApiError,
  });

  const state = combineStates({
    job: toApiState(job),
    summary: toApiState(summary),
    corrected: toApiState(corrected),
  });

  return { state, save, approve };
}
