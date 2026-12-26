/**
 * Backend timestamps are UTC but may be serialized without a trailing Z or offset.
 * Normalize them before parsing so browsers don't treat the value as local time.
 */
export function parseServerDate(value: string): Date {
  const hasTimezone = /(?:[zZ]|[+-]\d{2}:?\d{2})$/.test(value);
  return new Date(hasTimezone ? value : `${value}Z`);
}
