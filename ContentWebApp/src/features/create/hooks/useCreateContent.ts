import { useMutation } from '@tanstack/react-query';
import type { ContentCreate } from '../../library/types/content.types';
import { createContent, uploadContentFile } from '../api/content';
import { useCreateMutationOptions } from './useCreateMutationOptions';

interface AudioUploadInput {
  file: File;
  payload: ContentCreate;
}

export function useCreateContentAudio() {
  return useMutation({
    mutationFn: async ({ file, payload }: AudioUploadInput) => {
      return createContent({ ...payload, file_url: await uploadContentFile(file) });
    },
    ...useCreateMutationOptions('create.contentSaved', '/jobs'),
  });
}
