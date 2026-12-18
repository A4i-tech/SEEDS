const SECOND_LEVEL_SUFFIX = /\.(?:ac|co|com|edu|gov|net|org)\.[a-z]{2}$/;

export function deriveNameFromDomain(domain: string): string {
  const host = domain.toLowerCase().replace(/^www\./, '');
  const withoutSuffix = SECOND_LEVEL_SUFFIX.test(host)
    ? host.replace(SECOND_LEVEL_SUFFIX, '')
    : host.replace(/\.[^.]+$/, '');
  return withoutSuffix
    .split(/[-_.]/)
    .filter(Boolean)
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(' ');
}
