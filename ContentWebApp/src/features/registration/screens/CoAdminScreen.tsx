import { Button, Group, Stack, Text, Title } from '@mantine/core';
import { useDisclosure } from '@mantine/hooks';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import type { DataTableColumn } from '@shared/components/DataTable';
import { DataTable } from '@shared/components/DataTable';
import { LoadError } from '@shared/components/LoadError';
import { CoAdminFormModal } from '../components/CoAdminFormModal';
import { useCoAdmins } from '../hooks/useCoAdmins';
import type { CoAdmin } from '../types/registration.types';

export function CoAdminScreen() {
  const { t } = useTranslation();
  const { state, coAdmins, reload } = useCoAdmins();
  const [opened, { open, close }] = useDisclosure();
  const [page, setPage] = useState(1);

  const columns: DataTableColumn<CoAdmin>[] = [
    { key: 'name', header: t('registration.columns.name'), render: (row) => <Text variant="rowTitle">{row.name}</Text> },
    { key: 'email', header: t('registration.columns.email'), render: (row) => row.email },
  ];

  return (
    <Stack gap="md">
      <Group justify="space-between">
        <Title order={3}>{t('registration.tabs.coAdmins')}</Title>
        <Button onClick={open}>{t('registration.addCoAdmin')}</Button>
      </Group>
      <Text c="dimmed">{t('registration.coAdminHint')}</Text>
      {state.status === 'error' && <LoadError error={state.error} onRetry={reload} />}
      <DataTable<CoAdmin>
        columns={columns}
        rows={coAdmins}
        getRowId={(row) => row.id}
        loading={state.status === 'loading'}
        page={page}
        pageSize={10}
        onPageChange={setPage}
        emptyMessage={t('registration.emptyCoAdmins')}
      />
      {opened && <CoAdminFormModal onClose={close} />}
    </Stack>
  );
}
