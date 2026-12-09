export const ARTIFACT_DOWNLOADS = [
  { key: 'docx', ext: 'docx' },
  { key: 'pdf', ext: 'pdf' },
  { key: 'tex', ext: 'tex' },
  { key: 'translated_docx', ext: 'translated.docx' },
  { key: 'translated_pdf', ext: 'translated.pdf' },
  { key: 'translated_tex', ext: 'translated.tex' },
  { key: 'brf', ext: 'brf' },
  { key: 'braille_report', ext: 'braille.json' },
] as const;

export type ArtifactDownload = (typeof ARTIFACT_DOWNLOADS)[number];

export const availableDownloads = (artifacts: Record<string, string>): ArtifactDownload[] =>
  ARTIFACT_DOWNLOADS.filter((entry) => artifacts[entry.key]);

export const artifactFilename = (sourceName: string, entry: ArtifactDownload): string =>
  `${sourceName.replace(/\.pdf$/i, '')}.${entry.ext}`;
