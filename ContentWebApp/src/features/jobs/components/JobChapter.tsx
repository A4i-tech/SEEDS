import { Button, Group, Paper, Stack, Text, Title } from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useRole } from '@features/auth/store/useAuthStore';
import { LoadError } from '@shared/components/LoadError';
import { volunteerRole } from '@shared/utils/jwt';
import { notifyApiError } from '@shared/utils/notifyApiError';
import { getJobCatalog, putJobCatalog } from '../api/catalog';
import { useChapterPicker } from '../hooks/useChapterPicker';
import type { JobCatalog } from '../types/catalog.types';
import { jobKeys } from '../types/job.types';
import { ChapterPicker } from './ChapterPicker';
import { JobAlternatives } from './JobAlternatives';

function ChapterForm({ jobId, job, onDone }: { jobId: string; job: JobCatalog; onDone: () => void }) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const picker = useChapterPicker([{ id: jobId, name: job.source_name }], true, job.catalog);
  const [catalog] = picker.catalogs;
  const save = useMutation({
    mutationFn: putJobCatalog,
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: jobKeys.remediation });
      notifications.show({ message: t('chapters.saved') });
      onDone();
    },
    onError: notifyApiError,
  });

  return (
    <Stack gap="sm">
      <ChapterPicker picker={picker} />
      <Group>
        <Button disabled={!catalog} loading={save.isPending} onClick={() => catalog && save.mutate({ jobId, catalog })}>
          {t('chapters.save')}
        </Button>
      </Group>
    </Stack>
  );
}

export function JobChapter({ jobId }: { jobId: string }) {
  const { t } = useTranslation();
  const canEdit = useRole() !== volunteerRole;
  const [editing, setEditing] = useState(false);
  const toggle = useRef<HTMLButtonElement>(null);
  const { data: job, error } = useQuery({
    queryKey: [...jobKeys.remediation, 'catalog', jobId],
    queryFn: () => getJobCatalog(jobId),
  });

  if (error) return <LoadError error={error} />;
  if (!job) return <Text c="dimmed">{t('common.loading')}</Text>;
  const { catalog } = job;

  return (
    <Paper p="lg" radius="md">
      <Stack gap="sm" align="stretch">
        <Title order={2} size="h4">{t('chapters.heading')}</Title>
        {catalog ? (
          <>
            <Text>{t('chapters.mapped', { number: catalog.number, title: catalog.title })}</Text>
            <Text size="sm" c="dimmed">
              {t('chapters.mappedBook', {
                board: catalog.board_name,
                class: catalog.class,
                subject: catalog.subject,
                book: catalog.book_title,
                medium: catalog.medium,
                edition: catalog.edition,
              })}
            </Text>
          </>
        ) : (
          <Text>{t('chapters.none')}</Text>
        )}
        {canEdit && (
          <Group>
            <Button ref={toggle} variant="outline" aria-expanded={editing} onClick={() => setEditing(!editing)}>
              {editing ? t('chapters.cancel') : t(catalog ? 'chapters.change' : 'chapters.set')}
            </Button>
          </Group>
        )}
        {canEdit && editing && (
          <ChapterForm
            jobId={jobId}
            job={job}
            onDone={() => {
              setEditing(false);
              toggle.current?.focus();
            }}
          />
        )}
        {canEdit && catalog && <JobAlternatives jobId={jobId} />}
      </Stack>
    </Paper>
  );
}
