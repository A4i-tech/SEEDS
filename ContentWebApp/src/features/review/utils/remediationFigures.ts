export interface Figure {
  alt: string;
  label: string;
}

export type Segment =
  | { type: 'text'; markdown: string }
  | { type: 'raw'; markdown: string }
  | { type: 'figure'; imageName: string; figure: Figure };

// Matches a block that is only one figure, ![alt](images/name "description"), so images inside a paragraph stay text.
const FIGURE_BLOCK =/^!\[([^\]]*)\]\(images\/([^)\s"]+)(?:\s+"([^"]*)")?\)(?:\{alt="((?:[^"\\]|\\.)*)"\})?$/;

const oneLine = (text: string) => text.trim().replace(/\s*\n\s*/g, ' ');

// Display math is edited as plain text so the editor cannot reflow it.
const DISPLAY_MATH = /^\$\$[\s\S]*\$\$$/;
const isRawBlock = (block: string) => DISPLAY_MATH.test(block);

export function figureMarkdown(imageName: string, { alt, label }: Figure): string {
  if (!oneLine(label)) return `![${oneLine(alt)}](images/${imageName})`;
  return `![${oneLine(label)}](images/${imageName}){alt="${oneLine(alt).replace(/\\/g, '\\\\').replace(/"/g, '\\"')}"}`;
}

export function parseFigure(block: string): { imageName: string; figure: Figure } | undefined {
  const match = FIGURE_BLOCK.exec(block.trim());
  if (!match) return undefined;
  if (match[4] !== undefined) return { imageName: match[2], figure: { alt: match[4].replace(/\\(["\\])/g, '$1'), label: match[1] } };
  return { imageName: match[2], figure: { alt: match[3] ?? match[1], label: '' } };
}

export function splitSegments(page: string): Segment[] {
  const segments: Segment[] = [];
  let text: string[] = [];
  const flush = () => {
    if (text.length > 0) segments.push({ type: 'text', markdown: text.join('\n\n') });
    text = [];
  };
  for (const block of page.split(/\n{2,}/)) {
    const figure = parseFigure(block);
    if (figure) {
      flush();
      segments.push({ type: 'figure', ...figure });
    } else if (isRawBlock(block.trim())) {
      flush();
      segments.push({ type: 'raw', markdown: block });
    } else {
      text.push(block);
    }
  }
  flush();
  return segments;
}

export function joinSegments(segments: Segment[]): string {
  return segments
    .map((segment) => (segment.type === 'figure' ? figureMarkdown(segment.imageName, segment.figure) : segment.markdown))
    .join('\n\n');
}
