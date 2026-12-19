import fixture from "../../../fixtures/invoice_failure/initial-run.json";
import type { EventEnvelope, Run, Timeline } from "./types";
const events = fixture.events as EventEnvelope[];
export const fixtureRun: Run = { id: fixture.id, status: fixture.status, trace_id: fixture.trace_id, started_at: events[0]?.timestamp ?? "", event_count: events.length, final_output: (fixture as { final_output?: Record<string, unknown> }).final_output ?? {} };
export const fixtureTimeline: Timeline = { run_id: fixture.id, branch_id: fixture.branch_id, trace_id: fixture.trace_id, total: events.length, events };
