import { afterEach, describe, expect, it, vi } from 'vitest';

describe('env', () => {
  afterEach(() => {
    delete window.__ENV__;
    vi.resetModules();
  });

  it('exports the base URL from env.js', async () => {
    window.__ENV__ = { REACT_APP_API_BASE_URL: 'http://api.test' };
    const { API_BASE_URL } = await import('@/config/env');
    expect(API_BASE_URL).toBe('http://api.test');
  });

  it('exports the Umami values from env.js', async () => {
    window.__ENV__ = { REACT_APP_API_BASE_URL: 'http://api.test', REACT_APP_UMAMI_URL: 'http://umami.test', REACT_APP_UMAMI_WEBSITE_ID: 'site-1' };
    const { UMAMI_URL, UMAMI_WEBSITE_ID } = await import('@/config/env');
    expect([UMAMI_URL, UMAMI_WEBSITE_ID]).toEqual(['http://umami.test', 'site-1']);
  });

  it('throws naming the key when env.js lacks it', async () => {
    window.__ENV__ = {};
    await expect(import('@/config/env')).rejects.toThrow('Missing REACT_APP_API_BASE_URL in /env.js');
  });
});
