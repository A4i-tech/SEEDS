export interface Figure {
  alt: string;
  label: string;
}

// Matches a block that is only one figure, so images inside a paragraph stay text. A figure with a printed label is
// ![label](images/name){alt="alt text"}. A figure without one is ![alt](images/name), or an older draft's ![alt](images/name "description").
const FIGURE_BLOCK = /^!\[([^\]]*)\]\(images\/([^)\s"]+)(?:\s+"([^"]*)")?\)(?:\{alt="((?:[^"\\]|\\.)*)"\})?$/;

const oneLine = (text: string) => text.trim().replace(/\s*\n\s*/g, ' ');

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

export const placedFigures = (markdown: string) => new Set(markdown.split('\n').flatMap((line) => parseFigure(line)?.imageName ?? []));
