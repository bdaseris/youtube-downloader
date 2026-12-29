import type { Job } from './api';

const LOCALE = 'pt-BR';
const names = new Intl.DisplayNames([LOCALE], { type: 'language' });

export function bytes(value: number): string {
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let unit = 0;
  while (value >= 1000 && unit < units.length - 1) {
    value /= 1000;
    unit++;
  }
  return `${value.toLocaleString(LOCALE, { maximumFractionDigits: value < 10 && unit > 1 ? 1 : 0 })} ${units[unit]}`;
}

export function duration(seconds: number): string {
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = String(Math.floor(seconds % 60)).padStart(2, '0');
  return h ? `${h}:${String(m).padStart(2, '0')}:${s}` : `${m}:${s}`;
}

export const count = (value: number) => value.toLocaleString(LOCALE, { notation: 'compact' });
export const dateTime = (iso: string) => new Date(iso).toLocaleString(LOCALE, { dateStyle: 'short', timeStyle: 'short' });
/** Dates without a time are read as UTC, so they must be shown as UTC too. */
export const day = (iso: string) => new Date(iso).toLocaleDateString(LOCALE, { timeZone: 'UTC' });

export function language(code: string): string {
  try {
    const name = names.of(code.replace(/-orig$/, '')) ?? code;
    return name.charAt(0).toUpperCase() + name.slice(1);
  } catch {
    return code;
  }
}

export const jobTitle = (job: Job) => job.title || job.filename || job.url;
export const jobFormat = (job: Job) =>
  job.format === 'mp3' ? 'MP3' : `${job.format.toUpperCase()} ${job.height ?? `até ${job.quality}`}p`;

/** Same addresses the API accepts, to avoid asking for a preview too early. */
export function isVideoUrl(value: string): boolean {
  try {
    const url = new URL(value.trim());
    if (url.protocol !== 'https:') return false;
    const id =
      url.hostname === 'youtu.be'
        ? url.pathname.replaceAll('/', '')
        : /^(www\.|m\.)?youtube\.com$/.test(url.hostname)
          ? url.pathname === '/watch'
            ? url.searchParams.get('v')
            : url.pathname.match(/^\/shorts\/([^/]+)\/?$/)?.[1]
          : null;
    return /^[\w-]{11}$/.test(id ?? '');
  } catch {
    return false;
  }
}
