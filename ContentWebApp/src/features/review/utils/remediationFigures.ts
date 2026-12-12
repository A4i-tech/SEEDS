export interface Figure {
  alt: string;
}

import { PAGE_MARKER } from './remediationPages';

export type Segment =
  | { type: 'text'; markdown: string }
  | { type: 'raw'; markdown: string }
  | { type: 'figure'; imageName: string; figure: Figure };

// Matches a block that is only one figure, ![alt](images/name "description"), so images inside a paragraph stay text.
const FIGURE_BLOCK =/^!\[([^\]]*)\]\(images\/([^)\s"]+)(?:\s+"([^"]*)")?\)$/;

// Display math is edited as plain text so the editor cannot reflow it.
const DISPLAY_MATH = /^\$\$[\s\S]*\$\$$/;
const isRawBlock = (block: string) => DISPLAY_MATH.test(block);

export function figureMarkdown(imageName: string, { alt }: Figure): string {
  return `![${alt.trim().replace(/\s*\n\s*/g, ' ')}](images/${imageName})`;
}

export function splitSegments(page: string): Segment[] {
  return page.split(/\n{2,}/).map((block): Segment => {
    const match = FIGURE_BLOCK.exec(block.trim());
    if (match) return { type: 'figure', imageName: match[2], figure: { alt: match[3] ?? match[1] } };
    return { type: isRawBlock(block.trim()) ? 'raw' : 'text', markdown: block };
  });
}

export function leadingPages(segments: Segment[]): number[] {
  return segments
    .slice(0, 1)
    .filter((segment): segment is Extract<Segment, { type: 'text' }> => segment.type === 'text')
    .flatMap((segment) =>
      [...segment.markdown.matchAll(new RegExp(PAGE_MARKER, 'gi'))].slice(0, 1).map((match) => Number(match[1])),
    );
}

export function joinSegments(segments: Segment[]): string {
  return segments
    .map((segment) => (segment.type === 'figure' ? figureMarkdown(segment.imageName, segment.figure) : segment.markdown))
    .join('\n\n');
}
