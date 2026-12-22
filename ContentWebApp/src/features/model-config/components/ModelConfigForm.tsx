import { Alert, Button, Group, Paper, PasswordInput, Select, SimpleGrid, Stack, Text, TextInput } from '@mantine/core';
import { useForm } from '@mantine/form';
import { useTranslation } from 'react-i18next';
import { selectValue } from '@shared/utils/select';
import {
  MODEL_TASKS,
  buildTasks,
  type ModelConfig,
  type ModelTask,
  type TaskDrafts,
  type TaskInputs,
} from '../types/modelConfig.types';

export interface ModelConfigFormValues {
  language: string;
  subject: string;
  tasks: TaskInputs;
}

interface Props {
  config?: ModelConfig;
  languageOptions: { value: string; label: string }[];
  saving: boolean;
  error: string;
  onSubmit: (values: ModelConfigFormValues) => void;
  onCancel: () => void;
}

function initialDrafts(config?: ModelConfig): TaskDrafts {
  return Object.fromEntries(
    MODEL_TASKS.map((task) => {
      const stored = config?.tasks[task];
      return [task, { engine: stored?.engine ?? '', model: stored?.model ?? '', baseUrl: stored?.base_url ?? '', apiKey: '' }];
    }),
  ) as TaskDrafts;
}

export function ModelConfigForm({ config, languageOptions, saving, error, onSubmit, onCancel }: Props) {
  const { t } = useTranslation();
  const edit = config !== undefined;
  const form = useForm({
    initialValues: { language: config?.language ?? '', subject: config?.subject ?? '', drafts: initialDrafts(config) },
    validate: {
      language: (value, values) =>
        !edit && !value && !values.subject.trim() ? t('modelConfig.scopeRequired') : null,
    },
  });

  const handleSubmit = form.onSubmit(({ language, subject, drafts }) =>
    onSubmit({ language, subject: subject.trim(), tasks: buildTasks(drafts) }),
  );

  const taskField = (task: ModelTask, field: 'engine' | 'model' | 'baseUrl' | 'apiKey') =>
    form.getInputProps(`drafts.${task}.${field}`);

  return (
    <form onSubmit={handleSubmit}>
      <Stack gap="md" maw={720}>
        <Text size="sm" c="dimmed">{t('modelConfig.lookupOrder')}</Text>
        <Select
          label={t('modelConfig.language')}
          placeholder={t('modelConfig.anyLanguage')}
          data={languageOptions}
          clearable
          searchable
          disabled={edit}
          value={form.values.language || null}
          error={form.errors.language}
          onChange={(v) => form.setFieldValue('language', selectValue(v))}
        />
        <TextInput label={t('modelConfig.subject')} description={t('modelConfig.subjectHint')} maxLength={100} disabled={edit} {...form.getInputProps('subject')} />
        {MODEL_TASKS.map((task) => (
          <Paper key={task} p="md" radius="sm" withBorder>
            <Stack gap="xs">
              <Text variant="rowTitle">{t(`modelConfig.tasks.${task}`)}</Text>
              <SimpleGrid cols={{ base: 1, sm: 2 }}>
                <TextInput label={t('modelConfig.engine')} {...taskField(task, 'engine')} />
                <TextInput label={t('modelConfig.model')} {...taskField(task, 'model')} />
                <TextInput label={t('modelConfig.baseUrl')} {...taskField(task, 'baseUrl')} />
                <PasswordInput
                  label={t('modelConfig.apiKey')}
                  autoComplete="new-password"
                  maxLength={512}
                  placeholder={config?.tasks[task]?.api_key_masked ?? undefined}
                  description={config?.tasks[task]?.api_key_masked ? t('modelConfig.keepKeyHint') : undefined}
                  {...taskField(task, 'apiKey')}
                />
              </SimpleGrid>
            </Stack>
          </Paper>
        ))}
        {error && <Alert color="red" role="alert">{error}</Alert>}
        <Group gap="md">
          <Button type="submit" loading={saving}>{edit ? t('modelConfig.save') : t('modelConfig.create')}</Button>
          <Button type="button" variant="subtle" onClick={onCancel}>{t('dialog.cancel')}</Button>
        </Group>
      </Stack>
    </form>
  );
}
