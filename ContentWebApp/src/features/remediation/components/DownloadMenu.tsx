import { Anchor, Button, Menu } from '@mantine/core';
import { ChevronDown } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { useDownloadArtifact } from '../hooks/useDownloadArtifact';
import type { RemediationJob } from '../types/remediation.types';
import { availableDownloads } from '../utils/artifacts';

type DownloadMenuProps = {
  job: Pick<RemediationJob, 'job_id' | 'source_name' | 'artifacts'>;
} & ({ row: true; rowLabel: string } | { row: false });

export function DownloadMenu(props: DownloadMenuProps) {
  const { job } = props;
  const { t } = useTranslation();
  const download = useDownloadArtifact(job);
  const entries = availableDownloads(job.artifacts);
  return (
    <Menu position="bottom-end">
      <Menu.Target>
        {props.row ? (
          <Anchor component="button" type="button" variant="rowAction" aria-label={t('a11y.rowAction', { action: t('jobs.download'), name: props.rowLabel })}>
            {t('jobs.download')}
          </Anchor>
        ) : (
          <Button variant="outline" rightSection={<ChevronDown size={16} aria-hidden />} loading={download.isPending}>
            {t('jobs.download')}
          </Button>
        )}
      </Menu.Target>
      <Menu.Dropdown>
        {entries.length > 1 && (
          <Menu.Item onClick={() => entries.forEach((entry) => download.mutate(entry))}>
            {t('jobs.downloadAll')}
          </Menu.Item>
        )}
        {entries.map((entry) => (
          <Menu.Item key={entry.key} onClick={() => download.mutate(entry)}>
            {t(`makeAccessible.downloads.${entry.key}`)}
          </Menu.Item>
        ))}
      </Menu.Dropdown>
    </Menu>
  );
}
