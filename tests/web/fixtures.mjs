// A small state like the server sends, for the front-end tests.
export function journey(id, status, more = {}) {
  return {id, name: more.name || id, goal: `goal of ${id}`, steps: ["open", "do"],
          importance: 0.5, origin: "research", status, needs_account: false, evidence: [],
          shots: [], outcome: "", run_id: "run-1", seen_by: [], stopped_by: "", check: "",
          done_when: "", ...more};
}

export function state(journeys, more = {}) {
  return {
    app: {id: "demo", name: "Demo", platform: "android", first_party: ["demo.org", "play.google.com"]},
    book: {phase: "explore done", phase_detail: "", updated_at: "2026-01-01T00:10:00Z", journeys},
    feed: [], events: [], source: null, coverage: null, estimate: null, runs: [],
    run: {run_id: "run-1", is_latest: true, moves: 20, refused: 1, missed: 0, journeys_ended: 4,
          started_at: "2026-01-01T00:00:00Z", finished_at: "2026-01-01T00:10:00Z", timing: null,
          stopped: ""},
    ...more,
  };
}
