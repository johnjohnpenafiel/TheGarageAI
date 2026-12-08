/**
 * Small presentation helpers shared across the public surface — date
 * formatting for the index rows, post metadata, and source citations.
 */

const MONTHS = [
  "JAN",
  "FEB",
  "MAR",
  "APR",
  "MAY",
  "JUN",
  "JUL",
  "AUG",
  "SEP",
  "OCT",
  "NOV",
  "DEC",
];

/** "MAY 28, 2026" — full date (source citations). */
export function longDate(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return `${MONTHS[d.getUTCMonth()]} ${String(d.getUTCDate()).padStart(2, "0")}, ${d.getUTCFullYear()}`;
}


/**
 * Neon modifier class for a FORMAT tag chip — the manifesto triad's color
 * per format (Brief cyan / Deep Dive magenta / Roundup green), applied on
 * top of the base chip class wherever a format chip renders. Unknown
 * formats return "" and keep the chip's default gold.
 */
export function formatChipClass(format: string): string {
  switch (format) {
    case "Brief":
      return "tg-fmt-brief";
    case "Deep Dive":
      return "tg-fmt-deep-dive";
    case "Roundup":
      return "tg-fmt-roundup";
    default:
      return "";
  }
}

/**
 * The site's calendar timezone. Posts drop at 08:00 UTC (3–4 AM Eastern) and
 * the audience is US dealerships, so a post's date is its Eastern date — a
 * post published at 8:41 PM ET on Dec 7 is stored as Dec 8 01:41 UTC and
 * must still read "Dec 7".
 */
const SITE_TIME_ZONE = "America/New_York";

const DATE_ONLY = /^\d{4}-\d{2}-\d{2}$/;

const siteDateParts = new Intl.DateTimeFormat("en-US", {
  timeZone: SITE_TIME_ZONE,
  year: "numeric",
  month: "numeric",
  day: "numeric",
});

/**
 * "2026.7.17" — the index's dotted date (month unpadded, day padded).
 *
 * Timestamps (`published_at`) render as their Eastern calendar date. Bare
 * dates (a source's `published_date`, "2026-12-05") have no time of day, so
 * they're shown exactly as given — shifting them to Eastern would move them
 * back a day.
 */
export function dotDate(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  if (DATE_ONLY.test(iso)) {
    return `${d.getUTCFullYear()}.${d.getUTCMonth() + 1}.${String(
      d.getUTCDate(),
    ).padStart(2, "0")}`;
  }
  const parts = Object.fromEntries(
    siteDateParts.formatToParts(d).map((p) => [p.type, p.value]),
  );
  return `${parts.year}.${parts.month}.${parts.day.padStart(2, "0")}`;
}
