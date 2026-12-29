import { expect, test } from 'vitest';
import { bytes, day, duration, isVideoUrl, language } from '../format';
import { interval } from '../components/History';

test('formats values for reading', () => {
  expect(duration(65)).toBe('1:05');
  expect(duration(3725)).toBe('1:02:05');
  expect(bytes(950)).toBe('950 B');
  expect(bytes(4_600_000)).toBe('4,6 MB');
  expect(bytes(48_000_000)).toBe('48 MB');
  expect(day('2026-01-10')).toBe('10/01/2026');
  expect(language('pt-orig')).toBe('Português');
});

test('recognises only complete YouTube video links', () => {
  expect(isVideoUrl('https://www.youtube.com/watch?v=abcdefghijk&t=3')).toBe(true);
  expect(isVideoUrl('https://youtu.be/abcdefghijk?si=x')).toBe(true);
  expect(isVideoUrl('https://youtube.com/shorts/abcdefghijk')).toBe(true);
  expect(isVideoUrl('https://youtu.be/abc')).toBe(false);
  expect(isVideoUrl('http://youtu.be/abcdefghijk')).toBe(false);
  expect(isVideoUrl('https://youtube.com.evil.com/watch?v=abcdefghijk')).toBe(false);
});

test('a custom period includes its last day', () => {
  const { since, until } = interval('custom', '2026-03-01', '2026-03-01');
  expect(new Date(until!).getTime() - new Date(since!).getTime()).toBe(86_400_000);
  expect(interval('any', '', '')).toEqual({});
});
