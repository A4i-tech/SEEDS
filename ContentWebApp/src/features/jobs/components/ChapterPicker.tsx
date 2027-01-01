import { Alert, Button, Fieldset, Group, NumberInput, Select, SimpleGrid, Stack, Text, TextInput } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import { selectValue } from '@shared/utils/select';
import { bookValue, TYPED, type ChapterPickerState } from '../hooks/useChapterPicker';

const unique = (values: string[]) => [...new Set(values)].sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));

export function ChapterPicker({ picker }: { picker: ChapterPickerState }) {
  const { t } = useTranslation();
  const { pick, boards, books, inClass, inSubject, chapters, titles, rows, choose, edit } = picker;
  const failed = [boards, books, chapters].filter((query) => query.isError);
  const chapterOptions = [
    ...[...titles].map(([number, title]) => ({ value: String(number), label: `${number}. ${title}` })),
    { value: TYPED, label: t('chapters.typeOwn') },
  ];

  return (
    <Stack gap="sm">
      {failed.length > 0 && (
        <Group gap="xs">
          <Alert color="red" role="alert">{t('chapters.catalogFailed')}</Alert>
          <Button variant="subtle" size="sm" onClick={() => failed.forEach((query) => void query.refetch())}>
            {t('common.retry')}
          </Button>
        </Group>
      )}
      <SimpleGrid cols={{ base: 1, sm: 4 }}>
        <Select
          label={t('chapters.board')}
          value={pick.board || null}
          data={(boards.data ?? []).map((b) => ({ value: b.code, label: b.name }))}
          onChange={(v) => choose({ board: selectValue(v), klass: '', subject: '', book: '' })}
        />
        <Select
          label={t('chapters.class')}
          value={pick.klass || null}
          data={unique((books.data ?? []).map((b) => String(b.class)))}
          onChange={(v) => choose({ klass: selectValue(v), subject: '', book: '' })}
        />
        <Select
          label={t('chapters.subject')}
          value={pick.subject || null}
          data={unique(inClass.map((b) => b.subject))}
          onChange={(v) => choose({ subject: selectValue(v), book: '' })}
        />
        <Select
          label={t('chapters.book')}
          value={pick.book || null}
          data={unique(inSubject.map((b) => bookValue(b.medium, b.title, b.edition))).map((value) => {
            const [medium, title, edition] = JSON.parse(value) as string[];
            return { value, label: `${title} (${medium}, ${edition})` };
          })}
          onChange={(v) => choose({ book: selectValue(v) })}
        />
      </SimpleGrid>
      {books.data?.length === 0 && <Text size="sm" role="status">{t('chapters.noBooks')}</Text>}
      {picker.hasBook && chapters.isLoading && <Text size="sm" role="status">{t('common.loading')}</Text>}
      {picker.hasBook &&
        !chapters.isLoading &&
        rows.map((row) => (
          <Fieldset key={row.id} legend={row.name}>
            <Group align="flex-end" gap="sm">
              <Select
                label={t('chapters.chapterFor', { name: row.name })}
                value={row.choice}
                allowDeselect={false}
                data={chapterOptions}
                onChange={(v) => edit(row.id, { choice: selectValue(v) })}
              />
              {row.choice === TYPED && (
                <>
                  <NumberInput
                    label={t('chapters.numberFor', { name: row.name })}
                    min={1}
                    allowDecimal={false}
                    value={row.number}
                    onChange={(number) => edit(row.id, { number })}
                  />
                  <TextInput
                    label={t('chapters.titleFor', { name: row.name })}
                    value={row.title}
                    onChange={(e) => edit(row.id, { title: e.currentTarget.value })}
                  />
                </>
              )}
            </Group>
            {!row.catalog && <Text size="sm" mt="xs">{t('chapters.incomplete')}</Text>}
          </Fieldset>
        ))}
    </Stack>
  );
}
