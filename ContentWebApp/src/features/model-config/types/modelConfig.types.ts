import { z } from 'zod';

export const MODEL_TASKS = ['ocr', 'verify', 'block_tree', 'alt_text', 'translation', 'embedding'] as const;
export type ModelTask = (typeof MODEL_TASKS)[number];

const taskSchema = z.object({
  engine: z.string().nullable(),
  model: z.string().nullable(),
  base_url: z.string().nullable(),
  api_key_masked: z.string().nullable(),
});

export const modelConfigSchema = z.object({
  config_id: z.string(),
  language: z.string().nullable(),
  subject: z.string().nullable(),
  tasks: z.partialRecord(z.enum(MODEL_TASKS), taskSchema),
  created_at: z.string(),
  updated_at: z.string(),
});

export const modelConfigListSchema = z.object({ items: z.array(modelConfigSchema) });

export type ModelConfig = z.infer<typeof modelConfigSchema>;

export interface TaskInput {
  engine?: string;
  model?: string;
  base_url?: string;
  api_key?: string;
}

export type TaskInputs = Partial<Record<ModelTask, TaskInput>>;

export interface TaskDraft {
  engine: string;
  model: string;
  baseUrl: string;
  apiKey: string;
}

export type TaskDrafts = Record<ModelTask, TaskDraft>;

export const modelConfigKeys = { all: ['model-config'] as const };

export function buildTasks(drafts: TaskDrafts): TaskInputs {
  const tasks: TaskInputs = {};
  for (const task of MODEL_TASKS) {
    const { engine, model, baseUrl, apiKey } = drafts[task];
    const input: TaskInput = {};
    if (engine.trim()) input.engine = engine.trim();
    if (model.trim()) input.model = model.trim();
    if (baseUrl.trim()) input.base_url = baseUrl.trim();
    if (apiKey.trim()) input.api_key = apiKey.trim();
    if (Object.keys(input).length > 0) tasks[task] = input;
  }
  return tasks;
}
