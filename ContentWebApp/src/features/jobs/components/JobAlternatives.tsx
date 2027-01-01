import { Badge, Button, Group, Stack, Text, Title } from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { LoadError } from '@shared/components/LoadError';
import { formatRelativeTime } from '@shared/utils/format';
import { notifyApiError } from '@shared/utils/notifyApiError';
import { chooseJob, compareJobs, getAlternatives } from '../api/catalog';
import { jobKeys } from '../types/job.types';

function Differences({ jobId, other, name }: { jobId: string; other: string; name: string }) {
  const { t } = useTranslation();
  const { data, error } = useQuery({
    queryKey: [...jobKeys.remediation, 'compare', jobId, other],
    queryFn: () => compareJobs(jobId, other),
  });

  if (error) return <LoadError error={error} />;
  if (!data) return <Text role="status">{t('common.loading')}</Text>;
  const changes = data.filter((block) => block.op !== 'equal');
  if (changes.length === 0) return <Text role="status">{t('chapters.noDifferences')}</Text>;

  return (
    <Stack gap="sm">
      <Text role="status">{t('chapters.differenceCount', { count: changes.length })}</Text>
      {changes.map((block, index) => (
        <Stack key={index} gap={4}>
          <Title order={4} size="h6">
            {t(`chapters.ops.${block.op}`, { index: index + 1, name })}
          </Title>
          {[
            { label: t('chapters.thisJob'), paragraphs: block.left },
            { label: name, paragraphs: block.right },
          ]
            .filter((side) => side.paragraphs.length > 0)
            .map((side, sideIndex) => (
              <div key={sideIndex}>
                <Text size="sm" fw={700}>{side.label}</Text>
                <Text size="sm" style={{ whiteSpace: 'pre-wrap' }}>{side.paragraphs.join('\n\n')}</Text>
              </div>
            ))}
        </Stack>
      ))}
    </Stack>
  );
}

export function JobAlternatives({ jobId }: { jobId: string }) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const [compared, setCompared] = useState('');
  const { data: items, error } = useQuery({
    queryKey: [...jobKeys.remediation, 'alternatives', jobId],
    queryFn: () => getAlternatives(jobId),
  });
  const choose = useMutation({
    mutationFn: ({ id }: { id: string; name: string }) => chooseJob(id),
    onSuccess: (_, { name }) => {
      notifications.show({ message: t('chapters.chose', { name }) });
      return queryClient.invalidateQueries({ queryKey: jobKeys.remediation });
    },
    onError: notifyApiError,
  });

  if (error) return <LoadError error={error} />;
  if (!items || (items.length < 2 && (items[0]?.chosen || items[0]?.status !== 'verified'))) return null;

  return (
    <Stack gap="sm">
      <Title order={3} size="h5">{t('chapters.alternatives')}</Title>
      <Stack component="ul" gap="md" m={0} pl="md">
        {items.map((item) => {
          const name = item.title || item.source_name;
          const own = item.job_id === jobId;
          return (
            <li key={item.job_id}>
              <Stack gap="xs">
                <Group gap="sm">
                  <Text fw={600}>{name}</Text>
                  {own && <Badge variant="outline">{t('chapters.thisJob')}</Badge>}
                  {item.chosen && <Badge>{t('chapters.chosen')}</Badge>}
                  <Text size="sm" c="dimmed">
                    {item.status === 'verified'
                      ? t('chapters.verified', { when: item.verified_at ? formatRelativeTime(item.verified_at) : '' })
                      : t('chapters.notVerified')}
                  </Text>
                </Group>
                <Group gap="sm">
                  {!own && (
                    <Button
                      variant="default"
                      size="compact-md"
                      aria-expanded={compared === item.job_id}
                      aria-label={t('chapters.differencesLabel', { name })}
                      onClick={() => setCompared(compared === item.job_id ? '' : item.job_id)}
                    >
                      {t('chapters.differences')}
                    </Button>
                  )}
                  {item.status === 'verified' && (
                    <Button
                      variant="outline"
                      size="compact-md"
                      aria-disabled={item.chosen}
                      data-disabled={item.chosen || undefined}
                      loading={choose.isPending && choose.variables.id === item.job_id}
                      aria-label={t('chapters.chooseLabel', { name })}
                      onClick={() => {
                        if (!item.chosen) choose.mutate({ id: item.job_id, name });
                      }}
                    >
                      {t('chapters.choose')}
                    </Button>
                  )}
                </Group>
                {compared === item.job_id && <Differences jobId={jobId} other={item.job_id} name={name} />}
              </Stack>
            </li>
          );
        })}
      </Stack>
    </Stack>
  );
}
