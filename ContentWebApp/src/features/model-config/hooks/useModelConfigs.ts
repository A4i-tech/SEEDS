import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { notifications } from '@mantine/notifications';
import { useTranslation } from 'react-i18next';
import { useLanguages } from '@shared/hooks/useLanguages';
import { ApiError } from '@shared/services/apiClient';
import { toApiState } from '@shared/utils/apiState';
import { notifyApiError } from '@shared/utils/notifyApiError';
import {
  createModelConfig,
  deleteModelConfig,
  listModelConfigs,
  updateModelConfig,
  type CreateModelConfigInput,
} from '../api/modelConfig';
import { modelConfigKeys, type TaskInputs } from '../types/modelConfig.types';

export function useModelConfigs() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const query = useQuery({ queryKey: modelConfigKeys.all, queryFn: listModelConfigs });
  const state = toApiState(query);
  const { state: languagesState, options: languageOptions, languages } = useLanguages();

  const done = (key: string) => () => {
    notifications.show({ message: t(key) });
    void queryClient.invalidateQueries({ queryKey: modelConfigKeys.all });
  };

  const create = useMutation({
    mutationFn: (input: CreateModelConfigInput) => createModelConfig(input),
    onSuccess: done('modelConfig.created'),
  });
  const update = useMutation({
    mutationFn: ({ id, tasks }: { id: string; tasks: TaskInputs }) => updateModelConfig(id, tasks),
    onSuccess: done('modelConfig.updated'),
  });
  const remove = useMutation({
    mutationFn: deleteModelConfig,
    onSuccess: done('modelConfig.deleted'),
    onError: notifyApiError,
  });

  const saveError = create.error ?? update.error;
  let saveErrorMessage = '';
  if (saveError instanceof ApiError && saveError.status === 409) saveErrorMessage = t('modelConfig.errors.duplicate');
  else if (saveError instanceof ApiError && saveError.status === 422) {
    const items = saveError.details.validation_errors.map(({ loc, msg }) => `${loc.slice(1).join('.')}: ${msg.replace(/^Value error, /, '')}`);
    saveErrorMessage = items.length ? items.join('; ') : t('modelConfig.errors.invalid', { detail: saveError.message });
  }
  else if (saveError) saveErrorMessage = saveError.message;

  return {
    state,
    items: state.status === 'done' ? state.data : [],
    languagesState,
    languageOptions,
    languageName: (code: string) => languages.find((l) => l.code === code)?.name ?? code,
    create: create.mutate,
    update: update.mutate,
    remove: remove.mutate,
    saving: create.isPending || update.isPending,
    saveErrorMessage,
    resetSaveError: () => {
      create.reset();
      update.reset();
    },
  };
}
