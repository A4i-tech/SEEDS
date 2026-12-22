import { Alert, Anchor, Button, Group, Stack, Text } from '@mantine/core';
import { Plus } from 'lucide-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { openConfirmDialog } from '@shared/components/ConfirmDialog';
import { DataTable, type DataTableColumn } from '@shared/components/DataTable';
import { PageTitle } from '@shared/components/PageTitle';
import { RowActions } from '@shared/components/RowActions';
import { ModelConfigForm, type ModelConfigFormValues } from '../components/ModelConfigForm';
import { useModelConfigs } from '../hooks/useModelConfigs';
import { MODEL_TASKS, type ModelConfig } from '../types/modelConfig.types';

export function ModelConfigScreen() {
  const { t } = useTranslation();
  const { state, items, languagesState, languageOptions, languageName, create, update, remove, saving, saveErrorMessage, resetSaveError } =
    useModelConfigs();
  const [editing, setEditing] = useState<ModelConfig | 'new' | null>(null);
  const [page, setPage] = useState(1);

  const close = () => {
    resetSaveError();
    setEditing(null);
  };

  const submit = ({ language, subject, tasks }: ModelConfigFormValues) => {
    if (editing === 'new') {
      create({ ...(language && { language }), ...(subject && { subject }), tasks }, { onSuccess: close });
    } else if (editing) {
      update({ id: editing.config_id, tasks }, { onSuccess: close });
    }
  };

  const confirmRemove = (row: ModelConfig) =>
    openConfirmDialog({
      title: t('modelConfig.deleteTitle'),
      body: t('modelConfig.deleteBody'),
      confirmLabel: t('modelConfig.deleteConfirm'),
      cancelLabel: t('dialog.cancel'),
      onConfirm: () => remove(row.config_id),
    });

  const columns: DataTableColumn<ModelConfig>[] = [
    { key: 'language', header: t('modelConfig.language'), render: (row) => <Text size="sm">{row.language ? languageName(row.language) : t('modelConfig.any')}</Text> },
    { key: 'subject', header: t('modelConfig.subject'), render: (row) => <Text size="sm">{row.subject ?? t('modelConfig.any')}</Text> },
    {
      key: 'tasks',
      header: t('modelConfig.tasksSet'),
      render: (row) => (
        <Text size="sm">
          {MODEL_TASKS.filter((task) => row.tasks[task]).map((task) => t(`modelConfig.tasks.${task}`)).join(', ')}
        </Text>
      ),
    },
  ];

  if (editing) {
    return (
      <Stack gap="md">
        <PageTitle title={t(editing === 'new' ? 'modelConfig.addTitle' : 'modelConfig.editTitle')} />
        <ModelConfigForm
          key={editing === 'new' ? 'new' : editing.config_id}
          config={editing === 'new' ? undefined : editing}
          languageOptions={languageOptions}
          saving={saving}
          error={saveErrorMessage}
          onSubmit={submit}
          onCancel={close}
        />
      </Stack>
    );
  }

  return (
    <Stack gap="md">
      <Group justify="space-between" align="flex-start" wrap="wrap" gap="md">
        <PageTitle title={t('modelConfig.title')} />
        <Button leftSection={<Plus size={16} aria-hidden />} onClick={() => setEditing('new')}>
          {t('modelConfig.add')}
        </Button>
      </Group>
      <Text c="dimmed">{t('modelConfig.description')}</Text>
      <Text size="sm" c="dimmed">{t('modelConfig.lookupOrder')}</Text>
      {state.status === 'error' && <Alert>{state.error.message}</Alert>}
      {languagesState.status === 'error' && <Alert>{languagesState.error.message}</Alert>}
      <DataTable<ModelConfig>
        columns={columns}
        rows={items}
        getRowId={(row) => row.config_id}
        loading={state.status === 'loading'}
        page={page}
        pageSize={10}
        onPageChange={setPage}
        emptyMessage={t('modelConfig.empty')}
        actionsLabel={t('modelConfig.actions')}
        actions={(row) => (
          <RowActions>
            <Anchor component="button" type="button" variant="rowAction" onClick={() => setEditing(row)}>
              {t('modelConfig.edit')}
            </Anchor>
            <Anchor component="button" type="button" variant="rowAction" c="red" onClick={() => confirmRemove(row)}>
              {t('modelConfig.delete')}
            </Anchor>
          </RowActions>
        )}
      />
    </Stack>
  );
}
