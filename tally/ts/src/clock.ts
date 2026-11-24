// Time. Everything tally stores is UTC, to the millisecond.

export function now(): Date {
  return new Date();
}

/** 2026-11-16T09:30:00.123Z */
export function iso(t: Date): string {
  return t.toISOString();
}

const DATE = /^\d{4}-\d{2}-\d{2}$/;
const TIMESTAMP = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})$/;

/** A date (midnight UTC) or a timestamp with an explicit offset. Throws RangeError otherwise. */
export function parseInstant(value: string): Date {
  if (DATE.test(value)) {
    const t = new Date(`${value}T00:00:00Z`);
    if (Number.isNaN(t.getTime())) throw new RangeError(`not a date: ${value}`);
    return t;
  }
  if (!TIMESTAMP.test(value)) throw new RangeError("timestamp needs an offset, e.g. Z");
  const t = new Date(value);
  if (Number.isNaN(t.getTime())) throw new RangeError(`not a timestamp: ${value}`);
  return t;
}
