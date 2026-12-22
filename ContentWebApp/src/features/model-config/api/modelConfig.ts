import { apiClient } from '@shared/services/apiClient';
import {
  modelConfigListSchema,
  modelConfigSchema,
  type ModelConfig,
  type TaskInputs,
} from '../types/modelConfig.types';

const BASE = '/textbook-remediation/model-configs';

export interface CreateModelConfigInput {
  language?: string;
  subject?: string;
  tasks: TaskInputs;
}

export async function listModelConfigs(): Promise<ModelConfig[]> {
  const { data } = await apiClient.get(BASE);
  return modelConfigListSchema.parse(data).items;
}

export async function createModelConfig(input: CreateModelConfigInput): Promise<ModelConfig> {
  const { data } = await apiClient.post(BASE, input);
  return modelConfigSchema.parse(data);
}

export async function updateModelConfig(id: string, tasks: TaskInputs): Promise<ModelConfig> {
  const { data } = await apiClient.put(`${BASE}/${encodeURIComponent(id)}`, { tasks });
  return modelConfigSchema.parse(data);
}

export async function deleteModelConfig(id: string): Promise<void> {
  await apiClient.delete(`${BASE}/${encodeURIComponent(id)}`);
}
