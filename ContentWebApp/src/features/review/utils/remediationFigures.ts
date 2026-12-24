import type { Diagram } from '../api/review';

export interface Figure {
  alt: string;
  label: string;
}

export type FigureAttrs = Figure & { imageName: string };

const FIGURE = String.raw`!\[((?:\\.|(?!\]\()[^\\\n])*)\]\(images\/([^)\s"]+)\)\{alt="((?:[^"\\]|\\.)*)"\}`;
const FIGURE_BLOCK = new RegExp(`^${FIGURE}$`);
const INLINE_ATOM = new RegExp(String.raw`<math\b[\s\S]*?<\/math>(?:\s*<!--\s*spoken:[\s\S]*?-->)?|${FIGURE}`, 'g');
const RAW_TAG = /<x-raw v="([^"]*)"\/>/g;

const oneLine = (text: string) => text.trim().replace(/\s*\n\s*/g, ' ');

export function figureMarkdown(imageName: string, { alt, label }: Figure): string {
  return `![${oneLine(label).replace(/\\(?=[\\[\]]|$)|[[\]]/g, '\\$&')}](images/${imageName}){alt="${oneLine(alt).replace(/\\/g, '\\\\').replace(/"/g, '\\"')}"}`;
}

export function diagramMarkdown({ image_name, alt_text }: Diagram): string {
  return figureMarkdown(image_name, { alt: alt_text, label: '' });
}

export function usesImage(markdown: string, imageName: string): boolean {
  return markdown.includes(`](images/${imageName})`);
}

export function parseFigure(block: string): FigureAttrs | undefined {
  const match = FIGURE_BLOCK.exec(block.trim());
  if (!match) return undefined;
  return { imageName: match[2], alt: match[3].replace(/\\(["\\])/g, '$1'), label: match[1].replace(/\\([\\[\]])/g, '$1') };
}

export function maskInline(markdown: string): string {
  return markdown.replace(INLINE_ATOM, (match, _label, _name, _alt, offset: number) => {
    const ownBlock =
      match.startsWith('!') &&
      /(^|\n\s*\n)[ \t]*$/.test(markdown.slice(0, offset)) &&
      /^[ \t]*($|\n\s*($|\n))/.test(markdown.slice(offset + match.length));
    return ownBlock ? match : `<x-raw v="${encodeURIComponent(match)}"/>`;
  });
}

export function unmaskInline(markdown: string): string {
  return markdown.replace(RAW_TAG, (_, encoded: string) => decodeURIComponent(encoded));
}
