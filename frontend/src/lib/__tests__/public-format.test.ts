import { describe, expect, it } from "vitest";

import { dotDate } from "../public-format";

describe("dotDate", () => {
  it("shows a post timestamp as its Eastern calendar date", () => {
    // 8:41 PM ET on Dec 7 — stored as Dec 8 in UTC.
    expect(dotDate("2026-12-08T01:41:59.226512Z")).toBe("2026.12.07");
  });

  it("keeps the scheduled 08:00 UTC drop on the same day", () => {
    expect(dotDate("2026-12-04T08:00:36Z")).toBe("2026.12.04");
  });

  it("handles daylight saving time (EDT, UTC-4)", () => {
    // 11:30 PM EDT on Jul 17.
    expect(dotDate("2026-07-18T03:30:00Z")).toBe("2026.7.17");
  });

  it("shows a bare source date exactly as given", () => {
    expect(dotDate("2026-12-05")).toBe("2026.12.05");
  });

  it("returns unparseable input unchanged", () => {
    expect(dotDate("not a date")).toBe("not a date");
  });
});
