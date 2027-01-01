import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { getBoards, getCatalogBooks, getCatalogChapters } from '../api/catalog';
import type { CatalogChapter } from '../types/catalog.types';

export const TYPED = 'typed';

interface Row {
  choice: string;
  number: number | string;
  title: string;
}

const EMPTY = { board: '', klass: '', subject: '', book: '' };

export const bookValue = (medium: string, title: string, edition: string) => JSON.stringify([medium, title, edition]);

export function useChapterPicker(files: { id: string; name: string }[], enabled: boolean, initial: CatalogChapter | null = null) {
  const [pick, setPick] = useState(() =>
    initial
      ? {
          board: initial.board_code,
          klass: String(initial.class),
          subject: initial.subject,
          book: bookValue(initial.medium, initial.book_title, initial.edition),
        }
      : EMPTY,
  );
  const [edits, setEdits] = useState<Record<string, Partial<Row>>>(() =>
    initial ? { [files[0].id]: { choice: TYPED, number: initial.number, title: initial.title } } : {},
  );

  const boards = useQuery({ queryKey: ['catalog', 'boards'], queryFn: getBoards, enabled });
  const books = useQuery({
    queryKey: ['catalog', 'books', pick.board],
    queryFn: () => getCatalogBooks(pick.board),
    enabled: enabled && pick.board !== '',
  });

  const inClass = (books.data ?? []).filter((b) => String(b.class) === pick.klass);
  const inSubject = inClass.filter((b) => b.subject === pick.subject);
  const board = boards.data?.find((b) => b.code === pick.board);
  const book = inSubject.find((b) => bookValue(b.medium, b.title, b.edition) === pick.book);

  const chapters = useQuery({
    queryKey: ['catalog', 'chapters', pick.board, pick.klass, pick.subject, book?.medium],
    queryFn: () =>
      getCatalogChapters({ board: pick.board, class: Number(pick.klass), subject: pick.subject, medium: book!.medium }),
    enabled: enabled && !!book,
  });
  const titles = new Map([...(chapters.data ?? [])].sort((a, b) => a.number - b.number).map((c) => [c.number, c.title]));
  const numbers = [...titles.keys()];

  const rows = files.map((file, index) => {
    const row: Row = {
      choice: index < numbers.length ? String(numbers[index]) : TYPED,
      number: index + 1,
      title: '',
      ...edits[file.id],
    };
    const number = row.choice === TYPED ? row.number : Number(row.choice);
    const title = row.choice === TYPED ? row.title.trim() : titles.get(number as number);
    const catalog: CatalogChapter | null =
      enabled && board && book && !chapters.isLoading && typeof number === 'number' && title
        ? {
            board_code: board.code,
            board_name: board.name,
            state: board.state,
            class: book.class,
            subject: book.subject,
            medium: book.medium,
            book_title: book.title,
            edition: book.edition,
            number,
            title,
          }
        : null;
    return { ...file, ...row, catalog };
  });

  const choose = (next: Partial<typeof EMPTY>) => {
    setPick((current) => ({ ...current, ...next }));
    setEdits({});
  };

  return {
    pick,
    boards,
    books,
    inClass,
    inSubject,
    hasBook: !!book,
    chapters,
    titles,
    rows,
    catalogs: rows.map((row) => row.catalog),
    choose,
    edit: (id: string, next: Partial<Row>) => setEdits((current) => ({ ...current, [id]: { ...current[id], ...next } })),
  };
}

export type ChapterPickerState = ReturnType<typeof useChapterPicker>;
