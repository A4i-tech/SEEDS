import remarkMath from 'remark-math';
import remarkParse from 'remark-parse';
import { unified } from 'unified';

export interface RemediationPage {
  pageNum: number;
  marker: string;
  content: string;
}

const PAGE_MARKER = /<!--\s*page\s+(\d+)\s*-->/i;
const CHUNK_SIZE = 3500;
const blockParser = unified().use(remarkParse).use(remarkMath);

export function splitIntoPages(markdown: string): RemediationPage[] {
  if (!markdown) return [];
  const matches = [...markdown.matchAll(new RegExp(PAGE_MARKER, 'gi'))];

  if (matches.length === 0) {
    const chunks: RemediationPage[] = [];
    let current = '';
    for (const paragraph of markdown.split(/\n\n+/)) {
      if (current.length + paragraph.length > CHUNK_SIZE && current.length > 0) {
        chunks.push({ pageNum: chunks.length + 1, marker: '', content: current.trim() });
        current = paragraph;
      } else {
        current = current ? `${current}\n\n${paragraph}` : paragraph;
      }
    }
    if (current.trim()) chunks.push({ pageNum: chunks.length + 1, marker: '', content: current.trim() });
    return chunks;
  }

  return matches.map((match, i) => ({
    pageNum: parseInt(match[1], 10),
    marker: match[0],
    content: markdown.slice(match.index + match[0].length, matches[i + 1]?.index).trim(),
  }));
}

export function joinPages(pages: RemediationPage[]): string {
  return pages.flatMap((page) => [page.marker, page.content]).filter(Boolean).join('\n\n');
}

export function splitBlocks(markdown: string): string[] {
  return blockParser.parse(markdown).children.map(({ position }) => markdown.slice(position!.start.offset, position!.end.offset));
}
