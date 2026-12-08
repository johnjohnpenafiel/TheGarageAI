import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

import type { PipelineRun } from "@/lib/api";

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return { ...actual, listPipelineRuns: vi.fn() };
});

import { listPipelineRuns, triggerPipelineRun } from "@/lib/api";

import { MissedRunBanner } from "../overview/missed-run-banner";
import { RecentRuns } from "../overview/recent-runs";
import { defaultRunFormat, RunFormatPicker } from "../run-format-picker";

function run(overrides: Partial<PipelineRun> = {}): PipelineRun {
  return {
    id: "run-1",
    trigger: "scheduled",
    format: "Brief",
    started_at: "2026-12-07T08:00:00Z",
    finished_at: "2026-12-07T08:00:42Z",
    outcome: "published",
    skip_reason: null,
    error: null,
    writer_attempts: 1,
    post_id: "post-1",
    ...overrides,
  };
}

afterEach(() => {
  vi.clearAllMocks();
  vi.unstubAllGlobals();
});

describe("RecentRuns", () => {
  it("renders each run with its outcome, and the error under a failure", async () => {
    vi.mocked(listPipelineRuns).mockResolvedValue([
      run({
        id: "a",
        outcome: "failed",
        error: "BlogWriterError: meta_description Field required",
        writer_attempts: 3,
      }),
      run({ id: "b", outcome: "skipped", skip_reason: "below_threshold", writer_attempts: null }),
      run({ id: "c", trigger: "manual", format: "Deep Dive" }),
    ]);
    const onLoaded = vi.fn();
    render(<RecentRuns refreshKey={0} onLoaded={onLoaded} />);

    const rows = await screen.findAllByTestId("recent-run");
    expect(rows.map((r) => r.dataset.outcome)).toEqual(["failed", "skipped", "published"]);
    expect(rows[0]).toHaveTextContent(/Failed/i);
    expect(rows[0]).toHaveTextContent("meta_description Field required");
    expect(rows[0]).toHaveTextContent(/3 tries/i);
    expect(rows[1]).toHaveTextContent("Skipped: below_threshold");
    expect(rows[2]).toHaveTextContent(/Manual/i);
    expect(rows[2]).not.toHaveTextContent(/tries/i);
    expect(onLoaded).toHaveBeenCalledWith(expect.arrayContaining([expect.objectContaining({ id: "a" })]));
  });

  it("shows an empty state before any run is recorded", async () => {
    vi.mocked(listPipelineRuns).mockResolvedValue([]);
    render(<RecentRuns refreshKey={0} />);
    expect(await screen.findByTestId("recent-runs-empty")).toBeInTheDocument();
  });

  it("refetches when refreshKey changes", async () => {
    vi.mocked(listPipelineRuns).mockResolvedValue([run()]);
    const { rerender } = render(<RecentRuns refreshKey={0} />);
    await screen.findByTestId("recent-runs");
    rerender(<RecentRuns refreshKey={1} />);
    await waitFor(() => expect(listPipelineRuns).toHaveBeenCalledTimes(2));
  });
});

describe("MissedRunBanner", () => {
  it("names the missed slot", () => {
    render(<MissedRunBanner missedAt="2026-12-10T08:00:00Z" />);
    expect(screen.getByTestId("missed-run-banner")).toHaveTextContent(/Missed run/i);
    expect(screen.getByTestId("missed-run-banner")).toHaveTextContent(/DEC 10/);
  });
});

describe("run format picker", () => {
  it("defaults to the format today's scheduled run makes", () => {
    expect(defaultRunFormat(new Date(2026, 11, 7))).toBe("Brief"); // Mon
    expect(defaultRunFormat(new Date(2026, 11, 10))).toBe("Deep Dive"); // Thu
    expect(defaultRunFormat(new Date(2026, 11, 11))).toBe("Roundup"); // Fri
    expect(defaultRunFormat(new Date(2026, 11, 13))).toBe("Deep Dive"); // Sun
  });

  it("reports the chosen format", () => {
    const onChange = vi.fn();
    render(<RunFormatPicker value="Brief" onChange={onChange} />);
    fireEvent.click(screen.getByTestId("run-format-roundup"));
    expect(onChange).toHaveBeenCalledWith("Roundup");
    fireEvent.click(screen.getByTestId("run-format-brief")); // already active
    expect(onChange).toHaveBeenCalledTimes(1);
  });
});

describe("triggerPipelineRun", () => {
  it("sends the chosen format in the request body", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ skipped: true, reason: "x", article_count: 0 }), {
        status: 200,
      }),
    );
    vi.stubGlobal("fetch", fetchMock);
    await triggerPipelineRun("Roundup");
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/pipeline/run");
    expect(JSON.parse(init.body)).toEqual({ format: "Roundup" });
  });
});
