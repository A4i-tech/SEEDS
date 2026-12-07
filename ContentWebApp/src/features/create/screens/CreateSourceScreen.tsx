import { Button, FileInput, Group, Input, Paper, Stack, Text, TextInput } from '@mantine/core';
import { useForm } from '@mantine/form';
import { zodValidate } from '@shared/utils/schema';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { z } from 'zod';
import type { DataTableColumn } from '@shared/components/DataTable';
import { DataTable } from '@shared/components/DataTable';
import { LocalizedFields } from '../components/LocalizedFields';
import { useCreateQuiz } from '../hooks/useCreateQuiz';
import { localizedFieldsSchema, requireLocal, toLocalizedFields } from '../utils/localized';
import { AppBreadcrumbs } from '@shared/components/AppBreadcrumbs';
import { PageTitle } from '@shared/components/PageTitle';

const pageNumber = z.string().transform((value) => (value === '' ? '0' : value));

const sourceSchema = localizedFieldsSchema
  .extend({
    file: z.instanceof(File).nullable().refine((file) => file !== null, 'validation.required'),
    startPage: pageNumber,
    endPage: pageNumber,
    draft: z.string(),
    answer: z.string(),
    questions: z.array(z.object({ id: z.string(), text: z.string(), answer: z.string() })).min(1, 'validation.required'),
  })
  .superRefine(requireLocal)
  .refine((values) => Number(values.endPage) >= Number(values.startPage), { path: ['endPage'], message: 'validation.invalid' });

type DraftRow = z.infer<typeof sourceSchema>['questions'][number];

export function CreateSourceScreen() {
  const { t } = useTranslation();
  const [page, setPage] = useState(1);
  const createQuiz = useCreateQuiz();

  const form = useForm<z.input<typeof sourceSchema>>({
    initialValues: {
      file: null,
      startPage: '',
      endPage: '',
      draft: '',
      answer: '',
      questions: [],
      title: '',
      localTitle: '',
      theme: '',
      localTheme: '',
      language: '',
    },
    validate: zodValidate(sourceSchema),
  });

  const { file, draft, answer, questions } = form.values;

  const columns: DataTableColumn<DraftRow>[] = [
    { key: 'text', header: t('create.questionCol'), render: (row) => row.text },
    { key: 'answer', header: t('create.answerCol'), render: (row) => row.answer },
  ];

  const addQuestion = () => {
    const text = draft.trim();
    const answerText = answer.trim();
    if (text === '' || answerText === '') return;
    form.insertListItem('questions', { id: crypto.randomUUID(), text, answer: answerText });
    form.setValues({ draft: '', answer: '' });
  };

  return (
    <form
      onSubmit={form.onSubmit((values) => {
        const { file, startPage, endPage, questions, ...localized } = sourceSchema.parse(values);
        createQuiz.mutate({
          type: 'quiz',
          ...toLocalizedFields(localized),
          // TODO(A4i-tech/.github#647): upload `file` and send startPage/endPage to a source-scoping endpoint. Until then the range is informational only.
          description: `Source: ${file.name} pp.${Number(startPage)}-${Number(endPage)}`,
          questions: questions.map((q, qi) => ({
            question: { id: `q${qi + 1}`, text: q.text },
            options: [{ id: 'A', text: q.answer }],
            correct_option_id: 'A',
          })),
        });
      })}
    >
      <Stack gap="md">
        <AppBreadcrumbs crumbs={[{ label: t('nav.create'), to: '/create' }, { label: t('create.sourceTitle') }]} />
        <PageTitle title={t('create.sourceTitle')} />
        <Text c="dimmed">{t('create.sourceHint')}</Text>
        <Paper p="md" radius="md">
          <FileInput
            label={t('create.sourceFile')}
            accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            required
            {...form.getInputProps('file')}
          />
        </Paper>
        {file && (
          <Paper p="md" radius="md">
            <Stack gap="xs">
              <Text variant="label">{t('create.scopeTitle')}</Text>
              <Group gap="md" grow>
                <TextInput
                  miw={200}
                  label={t('create.startPage')}
                  type="number"
                  required
                  {...form.getInputProps('startPage')}
                />
                <TextInput
                  miw={200}
                  label={t('create.endPage')}
                  type="number"
                  required
                  {...form.getInputProps('endPage')}
                />
              </Group>
            </Stack>
          </Paper>
        )}
        <Paper p="md" radius="md">
          <Stack gap="xs">
            <Text variant="label">{t('create.draftTitle')}</Text>
            <LocalizedFields form={form} quiz />
            <Group gap="md" align="flex-end">
              <TextInput label={t('create.questionN', { n: questions.length + 1 })} {...form.getInputProps('draft')} />
              <TextInput label={t('create.answerCol')} {...form.getInputProps('answer')} />
              <Button variant="outline" onClick={addQuestion}>
                {t('create.addQuestion')}
              </Button>
            </Group>
            <DataTable<DraftRow>
              caption={t('create.draftCaption')}
              columns={columns}
              rows={questions}
              getRowId={(row) => row.id}
              page={page}
              pageSize={10}
              onPageChange={setPage}
              emptyMessage={t('create.sourceIncomplete')}
              actions={(row) => (
                <Button
                  variant="transparent"
                  size="sm"
                  onClick={() => form.removeListItem('questions', questions.indexOf(row))}
                >
                  {t('create.remove')}
                </Button>
              )}
              actionsLabel={t('create.remove')}
            />
            <Input.Error>{form.errors.questions}</Input.Error>
          </Stack>
        </Paper>
        <Group gap="md">
          <Button type="submit" loading={createQuiz.isPending}>
            {t('create.saveLibrary')}
          </Button>
        </Group>
      </Stack>
    </form>
  );
}
