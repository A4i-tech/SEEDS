import { PAGE_MARKER } from './remediationPages';

const FIGURE_LINE = String.raw`(?<![^\n])!\[[^\]]*\]\(images\/[^)\s"]+(?:\s+"[^"]*")?\)(?:\{alt="(?:[^"\\]|\\.)*"\})?(?![^\n])`;
const DISPLAY_MATH = String.raw`(?<![^\n])\$\$[\s\S]*?\$\$(?![^\n])`;
const INLINE = String.raw`<!--[\s\S]*?-->|<image\b[^>]*\/>|<math\b[\s\S]*?<\/math>|!\[[^\]]*\]\([^)]*\)|\$[^$\n]+\$|\\\||(?<!^|\n|> )>|\\`;
const RAW = new RegExp(`(${FIGURE_LINE}|${DISPLAY_MATH})|${INLINE}`, 'g');
export const TOKEN = /RAWTOKEN(\d+)END/g;
export const TOKEN_AT_START = /^RAWTOKEN(\d+)END/;

export const tokenFor = (index: number) => `RAWTOKEN${index}END`;

export function maskRaw(markdown: string, tokens: string[]): string {
  return markdown.replace(RAW, (match, block?: string) => {
    if (block) return match;
    tokens.push(match);
    return tokenFor(tokens.length - 1);
  });
}

export function unmaskRaw(text: string, tokens: string[]): string {
  return text.replace(TOKEN, (_, index) => tokens[Number(index)]);
}

export type RawKind = 'page' | 'figure' | 'math' | 'char';

export function describeRaw(raw: string): { kind: RawKind; page: string } {
  const page = PAGE_MARKER.exec(raw)?.[1];
  if (page) return { kind: 'page', page };
  if (raw.startsWith('![') || raw.startsWith('<image')) return { kind: 'figure', page: '' };
  if (raw.startsWith('$') || raw.startsWith('<math')) return { kind: 'math', page: '' };
  return { kind: 'char', page: '' };
}
