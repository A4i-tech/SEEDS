import { Anchor, Group } from '@mantine/core';
import { useDisclosure } from '@mantine/hooks';
import { useNavigate } from '@tanstack/react-router';
import { useTranslation } from 'react-i18next';
import { openConfirmDialog } from '@shared/components/ConfirmDialog';
import { DownloadMenu } from '@features/remediation/components/DownloadMenu';
import { RowActions } from '@shared/components/RowActions';
import { useRole } from '@features/auth/store/useAuthStore';
import { useDeleteRemediationJob } from '../hooks/useJobs';
import { JOB_ACTION, flowRoute, type JobRow } from '../types/job.types';
import { availableDownloads } from '@features/remediation/utils/artifacts';
import { AssignVolunteerModal } from './AssignVolunteerModal';

export function JobRowAction({ row }: { row: JobRow }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const go = () => {
    if (row.type === 'make-accessible' && (row.status === 'needs-review' || row.status === 'done')) {
      return navigate({ to: '/review/remediate/$jobId', params: { jobId: row.id } });
    }
    if (row.type === 'make-accessible') return navigate({ to: '/make-accessible/$jobId', params: { jobId: row.id } });
    if (row.type === 'course-sync') return navigate({ to: '/jobs/$jobId', params: { jobId: row.id } });
    return navigate({ to: flowRoute[row.type] });
  };
  const role = useRole();
  const [assigning, { open: openAssign, close: closeAssign }] = useDisclosure();
  const remove = useDeleteRemediationJob();
  const confirmRemove = () =>
    openConfirmDialog({
      title: t('jobs.deleteTitle'),
      body: t('jobs.deleteBody'),
      confirmLabel: t('jobs.deleteConfirm'),
      cancelLabel: t('dialog.cancel'),
      onConfirm: () => remove.mutate(row.id),
    });
  const action = JOB_ACTION[row.status];
  return (
    <Group gap="sm" wrap="nowrap">
      <RowActions>
        {row.status !== 'failed' && (
          <Anchor component="button" type="button" variant="rowAction" aria-label={t('a11y.rowAction', { action: t(action.labelKey), name: row.title })} onClick={() => void go()}>
            {t(action.labelKey)}
          </Anchor>
        )}
        {row.remediation && availableDownloads(row.remediation.artifacts).length > 0 && (
          <DownloadMenu job={row.remediation} row rowLabel={row.title} />
        )}
        {row.remediation && role === 'tenant' && (
          <Anchor component="button" type="button" variant="rowAction" aria-label={t('a11y.rowAction', { action: t('jobs.assign'), name: row.title })} onClick={openAssign}>
            {t('jobs.assign')}
          </Anchor>
        )}
        {row.type === 'make-accessible' && role === 'tenant' && (
          <Anchor component="button" type="button" variant="rowAction" aria-label={t('a11y.rowAction', { action: t('jobs.delete'), name: row.title })} c="red" onClick={confirmRemove}>
            {t('jobs.delete')}
          </Anchor>
        )}
      </RowActions>
      {assigning && row.remediation && <AssignVolunteerModal job={row.remediation} onClose={closeAssign} />}
    </Group>
  );
}
