import { readdirSync, readFileSync, statSync } from 'node:fs';
import { dirname, join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';

const SRC = join(dirname(fileURLToPath(import.meta.url)), '..', '..', '..', 'src');

function walk(dir: string, out: string[] = []): string[] {
  for (const entry of readdirSync(dir)) {
    const path = join(dir, entry);
    if (statSync(path).isDirectory()) walk(path, out);
    else if (/\.(ts|tsx)$/.test(entry)) out.push(path);
  }
  return out;
}

function importsOf(file: string): string[] {
  return [...readFileSync(file, 'utf8').matchAll(/(?:import|export)[^'"]*['"](@[^'"]+)['"]/g)].map((match) => match[1]);
}

function violations(root: string, forbidden: string) {
  return walk(join(SRC, root)).flatMap((file) =>
    importsOf(file)
      .filter((spec) => spec.startsWith(forbidden))
      .map((spec) => `${relative(SRC, file)} -> ${spec}`),
  );
}

describe('architecture boundaries', () => {
  it('features never import from app', () => {
    expect(violations('features', '@app/')).toEqual([]);
  });

  it('shared never imports from features or app', () => {
    expect([...violations('shared', '@features/'), ...violations('shared', '@app/')]).toEqual([]);
  });

  it('make-accessible and review never import from jobs', () => {
    expect([...violations('features/make-accessible', '@features/jobs'), ...violations('features/review', '@features/jobs')]).toEqual([]);
  });

  it('remediation never imports from the features that depend on it', () => {
    const dependants = ['@features/jobs', '@features/make-accessible', '@features/review'];
    expect(dependants.flatMap((dependant) => violations('features/remediation', dependant))).toEqual([]);
  });

  it('jobs never import from make-accessible', () => {
    expect(violations('features/jobs', '@features/make-accessible')).toEqual([]);
  });
});
