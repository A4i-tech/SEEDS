export interface Figure {
  alt: string;
  label: string;
}

// Matches a block that is only one figure, ![alt](images/name "description"), so images inside a paragraph stay text.
const FIGURE_BLOCK =/^!\[([^\]]*)\]\(images\/([^)\s"]+)\)\{alt="((?:[^"\\]|\\.)*)"\}$/;

const oneLine = (text: string) => text.trim().replace(/\s*\n\s*/g, ' ');

export function figureMarkdown(imageName: string, { alt, label }: Figure): string {
  return `![${oneLine(label)}](images/${imageName}){alt="${oneLine(alt).replace(/\\/g, '\\\\').replace(/"/g, '\\"')}"}`;
}

export function parseFigure(block: string): { imageName: string; figure: Figure } | undefined {
  const match = FIGURE_BLOCK.exec(block.trim());
  if (!match) return undefined;
  return { imageName: match[2], figure: { alt: match[3].replace(/\\(["\\])/g, '$1'), label: match[1] } };
}

export const placedFigures = (markdown: string) => new Set(markdown.split('\n').flatMap((line) => parseFigure(line)?.imageName ?? []));
