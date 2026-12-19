"use client";

import dynamic from "next/dynamic";
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, ArrowRight, Check, CircleDot, Download, GitBranch, LoaderCircle, Play, ShieldCheck, Sparkles } from "lucide-react";
import demoFixture from "../../../fixtures/invoice_failure/recruiter-demo.json";
import { api } from "@/lib/api";
import { fixtureRun } from "@/lib/fixture";
import type { Checkpoint, Comparison, ReplayJob, ReplayResult, RegressionResult, Run, RunBranch } from "@/lib/types";

const Editor = dynamic(() => import("@monaco-editor/react"), { ssr: false, loading: () => <div className="editor-loading">Loading Monaco JSON editor…</div> });
type Mode = "api" | "fixture";
type DemoFixture = {
  fixture_type: string;
  mode: string;
  source_run: { id: string; branch_id: string; events: unknown[] };
  corrected_branch: { branch_id: string; parent_branch_id: string; fork_checkpoint_id: string; fork_event_id: string; mode: string; events: unknown[]; final_output: Record<string, unknown>; final_state_hash: string };
  comparison: Comparison;
  regression: RegressionResult;
};
const demo = demoFixture as DemoFixture;
const defaultOverride = JSON.stringify([
  { id: "INV-009", issued_at: "2025-03-02", payment_status: "pending", total: 245 },
  { id: "INV-001", issued_at: "2025-01-10", payment_status: "paid", total: 120 },
], null, 2);

export function ReplayStudio({ mode, runs, initialRunId }: { mode: Mode; runs: Run[]; initialRunId: string }) {
  const queryClient = useQueryClient();
  const [runId, setRunId] = useState(initialRunId || (mode === "fixture" ? fixtureRun.id : ""));
  const [checkpointId, setCheckpointId] = useState("");
  const [overrideText, setOverrideText] = useState(defaultOverride);
  const [overrideError, setOverrideError] = useState("");
  const [jobId, setJobId] = useState("");
  const [createdBranchId, setCreatedBranchId] = useState("");
  const [replayResult, setReplayResult] = useState<ReplayResult | null>(null);
  const isFixture = mode === "fixture";
  const activeRunId = isFixture ? demo.source_run.id : runId;
  const checkpointQuery = useQuery({ queryKey: ["checkpoints", activeRunId], queryFn: () => api.checkpoints(activeRunId), enabled: !isFixture && Boolean(activeRunId) });
  const branchQuery = useQuery({ queryKey: ["branches", activeRunId], queryFn: () => api.branches(activeRunId), enabled: !isFixture && Boolean(activeRunId), refetchInterval: (query) => query.state.data?.items.some((item) => item.job_status === "queued" || item.job_status === "running") ? 1500 : false });
  const checkpoints = isFixture ? ((demo.source_run.events as { event_type: string; payload: Record<string, unknown> }[]).filter((event) => event.event_type === "checkpoint.saved").map((event) => event.payload) as unknown as Checkpoint[]) : checkpointQuery.data?.items ?? [];
  const selectedCheckpoint = checkpoints.find((item) => item.checkpoint_id === checkpointId) ?? checkpoints.find((item) => item.pending_node === "get_invoices") ?? checkpoints[0];
  const selectedCheckpointId = selectedCheckpoint?.checkpoint_id ?? "";
  const branchMutation = useMutation({ mutationFn: () => api.fork(activeRunId, { checkpoint_id: selectedCheckpointId, replacement: validateOverride(overrideText) }), onSuccess: (result) => { setJobId(result.job_id); setCreatedBranchId(result.branch_id); setOverrideError(""); } });
  const replayMutation = useMutation({ mutationFn: () => api.replay(activeRunId, `${activeRunId}:main`, selectedCheckpointId || undefined), onSuccess: setReplayResult });
  const jobQuery = useQuery({ queryKey: ["job", jobId], queryFn: () => api.job(jobId), enabled: Boolean(jobId), refetchInterval: (query) => isTerminal(query.state.data?.status) ? false : 1200 });

  useEffect(() => {
    if (jobQuery.data?.status === "succeeded") void queryClient.invalidateQueries({ queryKey: ["branches", activeRunId] });
  }, [activeRunId, jobQuery.data?.status, queryClient]);

  const handleFork = () => {
    if (!selectedCheckpointId) { setOverrideError("Select a checkpoint before creating a branch."); return; }
    if (selectedCheckpoint?.pending_node !== "get_invoices") { setOverrideError("Invoice override replay requires the checkpoint immediately before get_invoices."); return; }
    try { validateOverride(overrideText); setOverrideError(""); branchMutation.mutate(); }
    catch (error) { setOverrideError(error instanceof Error ? error.message : "Invalid invoice override."); }
  };

  return <div className="workflow-page">
    <div className="page-heading"><div><div className="eyebrow">RECORDED EXECUTION WORKBENCH</div><h1>Replay Studio</h1><p>Re-execute captured calls offline, or fork a compatible checkpoint with one validated tool override.</p></div>{!isFixture && runs.length > 0 && <label className="run-select-label">Source run<select aria-label="Select source run" value={activeRunId} onChange={(e) => { setRunId(e.target.value); setJobId(""); setCreatedBranchId(""); setReplayResult(null); }}><option value="" disabled>Select a run</option>{runs.map((run) => <option key={run.id} value={run.id}>{run.id} · {run.status}</option>)}</select></label>}</div>
    {isFixture && <FixtureBanner text="Fixture browsing · the original, corrected branch and regression report below are bundled recorded data. This screen will not execute replay or create a branch." />}
    {!isFixture && !activeRunId && <div className="panel workflow-empty"><Sparkles size={22} /><b>No recorded run selected</b><span>Create a synthetic demo run from Overview, then return here to replay or branch it.</span></div>}
    {activeRunId && <>
      <div className="replay-grid"><section className="panel workflow-card replay-card"><div className="workflow-card-head"><div><span className="step-number">01</span><div><h2>Recorded replay</h2><p>Captured provider outputs only · live calls are disabled</p></div></div><span className="mode-tag">OFFLINE</span></div><div className="replay-facts"><ReplayFact label="RUN" value={activeRunId} /><ReplayFact label="CHECKPOINT" value={selectedCheckpoint?.pending_node ?? "Start of run"} /><ReplayFact label="GRAPH REVISION" value={selectedCheckpoint?.graph_revision ?? "invoice-demo-v1"} /></div><label className="field-label">Resume from checkpoint<select aria-label="Replay checkpoint" value={selectedCheckpointId} onChange={(e) => setCheckpointId(e.target.value)} disabled={!checkpoints.length}>{checkpoints.map((cp) => <option key={cp.checkpoint_id} value={cp.checkpoint_id}>{cp.checkpoint_id} · before {cp.pending_node || "completion"}</option>)}</select></label>{selectedCheckpoint && <details className="checkpoint-preview"><summary>Inspect checkpoint state · {selectedCheckpoint.serializer_version ? `serializer v${selectedCheckpoint.serializer_version}` : "fixture"}</summary><pre>{JSON.stringify(selectedCheckpoint.state ?? {}, null, 2)}</pre></details>}{!isFixture ? <button className="button button-primary" disabled={!selectedCheckpointId || replayMutation.isPending || checkpointQuery.isLoading} onClick={() => replayMutation.mutate()}><Play size={15} />{replayMutation.isPending ? "Replaying recorded calls…" : "Replay recorded run"}</button> : <button className="button button-secondary" disabled title="Fixture browsing cannot execute a replay"><Play size={15} />API required to run replay</button>}{replayMutation.isError && <ErrorNote message={replayMutation.error.message} />}{replayResult && <div className={`result-callout ${replayResult.state_hash_matches ? "result-good" : "result-bad"}`}><span>{replayResult.state_hash_matches ? <Check size={16} /> : <AlertCircle size={16} />}</span><div><b>{replayResult.state_hash_matches ? "State hash matches source" : "State hash differs from source"}</b><small>{replayResult.event_count} events · {replayResult.mode} · {replayResult.final_state_hash.slice(0, 18)}…</small><p>{String(replayResult.final_output.answer ?? "")}</p></div></div>}</section>
      <section className="panel workflow-card fork-card"><div className="workflow-card-head"><div><span className="step-number">02</span><div><h2>Fork checkpoint</h2><p>Validated invoice-list override · mocked tools only</p></div></div><span className="mode-tag safe-tag"><ShieldCheck size={12} /> SAFE</span></div><label className="field-label">Fork before<select aria-label="Fork checkpoint" value={selectedCheckpointId} onChange={(e) => setCheckpointId(e.target.value)} disabled={!checkpoints.length}>{checkpoints.map((cp) => <option key={cp.checkpoint_id} value={cp.checkpoint_id} disabled={cp.pending_node !== "get_invoices"}>{cp.checkpoint_id} · before {cp.pending_node || "completion"}{cp.pending_node !== "get_invoices" ? " · not supported for invoice override" : ""}</option>)}</select></label><div className="editor-caption"><span>replacement · invoices.list</span><span>JSON · schema validated</span></div>{!isFixture ? <Editor height="252px" language="json" theme="vs-dark" value={overrideText} onChange={(value) => setOverrideText(value ?? "")} beforeMount={configureInvoiceSchema} options={{ minimap: { enabled: false }, fontSize: 12, lineNumbers: "on", scrollBeyondLastLine: false, tabSize: 2, wordWrap: "on", automaticLayout: true, ariaLabel: "Invoice list override JSON editor" }} /> : <pre className="fixture-json">{defaultOverride}</pre>}{overrideError && <ErrorNote message={overrideError} />}{!isFixture ? <button className="button button-primary" disabled={!selectedCheckpointId || branchMutation.isPending || selectedCheckpoint?.pending_node !== "get_invoices"} onClick={handleFork}><GitBranch size={15} />{branchMutation.isPending ? "Queueing branch…" : "Validate & create branch"}</button> : <button className="button button-secondary" disabled title="Fixture browsing is read-only"><GitBranch size={15} />API required to create branch</button>}
        {branchMutation.isError && <ErrorNote message={branchMutation.error.message} />}{jobId && <JobProgress job={jobQuery.data} loading={jobQuery.isLoading} error={jobQuery.error?.message} branchId={createdBranchId} />}</section></div>
      <BranchLineage mode={mode} runId={activeRunId} branches={isFixture ? undefined : branchQuery.data?.items} loading={!isFixture && branchQuery.isLoading} createdBranchId={createdBranchId} onExport={isFixture ? undefined : (branch) => downloadExport(activeRunId, branch)} />
    </>}
  </div>;
}

export function ComparePanel({ mode, runs, initialRunId }: { mode: Mode; runs: Run[]; initialRunId: string }) {
  const [runId, setRunId] = useState(initialRunId || fixtureRun.id);
  const [rightBranch, setRightBranch] = useState(demo.corrected_branch.branch_id);
  const isFixture = mode === "fixture";
  const activeRun = isFixture ? demo.source_run.id : runId;
  const branchesQuery = useQuery({ queryKey: ["branches", activeRun], queryFn: () => api.branches(activeRun), enabled: !isFixture && Boolean(activeRun) });
  const branchItems = isFixture ? [
    { id: demo.source_run.branch_id, run_id: demo.source_run.id, parent_branch_id: null, fork_event_id: null, fork_checkpoint_id: null, mode: "capture", job_id: null, job_status: null, final_output: null },
    { id: demo.corrected_branch.branch_id, run_id: demo.source_run.id, parent_branch_id: demo.corrected_branch.parent_branch_id, fork_event_id: demo.corrected_branch.fork_event_id, fork_checkpoint_id: demo.corrected_branch.fork_checkpoint_id, mode: "branch_replay", job_id: null, job_status: "succeeded", final_output: demo.corrected_branch.final_output },
  ] as RunBranch[] : branchesQuery.data?.items ?? [];
  const mainBranch = branchItems.find((branch) => !branch.parent_branch_id) ?? branchItems[0];
  const children = branchItems.filter((branch) => branch.parent_branch_id);
  const selectedRightBranch = children.some((item) => item.id === rightBranch) ? rightBranch : children[0]?.id ?? "";
  const comparisonQuery = useQuery({ queryKey: ["compare", activeRun, mainBranch?.id, selectedRightBranch], queryFn: () => api.compare(activeRun, mainBranch.id, selectedRightBranch), enabled: !isFixture && Boolean(mainBranch?.id && selectedRightBranch) });
  const comparison = isFixture ? demo.comparison : comparisonQuery.data;
  const leftOutput = isFixture ? demo.comparison.left_final_output : comparison?.left_final_output;
  const rightOutput = isFixture ? demo.corrected_branch.final_output : comparison?.right_final_output;
  return <div className="workflow-page"><div className="page-heading"><div><div className="eyebrow">BRANCH ANALYSIS</div><h1>Compare executions</h1><p>Inspect verified output/state differences and the first observed divergence.</p></div>{!isFixture && runs.length > 0 && <label className="run-select-label">Source run<select value={activeRun} aria-label="Comparison source run" onChange={(e) => { setRunId(e.target.value); setRightBranch(""); }}><option value="" disabled>Select a run</option>{runs.map((run) => <option key={run.id} value={run.id}>{run.id}</option>)}</select></label>}</div>
    {isFixture && <FixtureBanner text="Fixture browsing · comparison is a bundled result from the actual synthetic corrected branch. No new comparison is running." />}
    {!isFixture && <div className="compare-toolbar panel"><label>Baseline branch<select aria-label="Baseline branch" value={mainBranch?.id ?? ""} disabled><option value={mainBranch?.id}>{mainBranch?.id ?? "Loading branches…"}</option></select></label><label>Compare with<select aria-label="Compare with branch" value={selectedRightBranch} onChange={(e) => setRightBranch(e.target.value)}><option value="">Select corrected branch</option>{children.map((branch) => <option key={branch.id} value={branch.id}>{branch.id} · {branch.job_status ?? branch.mode}</option>)}</select></label>{comparisonQuery.isFetching && <LoaderCircle size={16} className="spin" />}</div>}
    {comparison && <><div className="divergence-banner"><CircleDot size={18} /><div><b>First observable divergence{comparison.first_observable_divergence ? ` · ${comparison.first_observable_divergence.node_name}` : " · none detected"}</b><span>{comparison.first_observable_divergence ? `Event ${comparison.first_observable_divergence.index + 1} · ${comparison.first_observable_divergence.reason}. This marks the earliest observed difference, not a proven root cause.` : "Normalized node outputs matched."}</span></div></div><div className="compare-columns"><OutputCard title="Original · main" branch={mainBranch?.id ?? demo.source_run.branch_id} output={leftOutput ?? {}} stateHash={comparison.left_state_hash} /><OutputCard title="Corrected · branch replay" branch={selectedRightBranch || demo.corrected_branch.branch_id} output={rightOutput ?? {}} stateHash={comparison.right_state_hash} /></div><section className="panel diff-panel"><div className="section-title"><div><h3>Observed differences</h3><p>Normalized JSON paths from the backend comparison</p></div><span className="tiny-pill">{comparison.output_differences.length} OUTPUT · {comparison.state_differences.length} STATE</span></div><DiffList title="Final output" items={comparison.output_differences} /><DiffList title="Final state" items={comparison.state_differences.slice(0, 24)} /></section></>}
    {!isFixture && !children.length && !branchesQuery.isLoading && <div className="panel workflow-empty"><GitBranch size={20} /><b>No completed branch to compare</b><span>Use Replay Studio to create a checkpoint branch. The comparison appears here after its job succeeds.</span></div>}{comparisonQuery.isError && <ErrorNote message={comparisonQuery.error.message} />}
  </div>;
}

export function RegressionLab({ mode }: { mode: Mode }) {
  const isFixture = mode === "fixture";
  const [result, setResult] = useState<RegressionResult | null>(null);
  const mutation = useMutation({ mutationFn: api.regression, onSuccess: setResult });
  const report = isFixture ? demo.regression : result;
  return <div className="workflow-page"><div className="page-heading"><div><div className="eyebrow">SYNTHETIC QUALITY GATE</div><h1>Regression Lab</h1><p>Run the real invoice selector regression against buggy and corrected LangGraph revisions.</p></div><button className="button button-primary" disabled={isFixture || mutation.isPending} title={isFixture ? "Connect the API to execute fresh graph runs" : undefined} onClick={() => mutation.mutate()}><Play size={15} />{isFixture ? "API required to execute" : mutation.isPending ? "Executing graph cases…" : "Run regression gate"}</button></div>
    {isFixture && <FixtureBanner text="Fixture browsing · this is the recorded regression output generated by actual LangGraph executions. It is not a new test run." />}{mutation.isError && <ErrorNote message={mutation.error.message} />}
    {report && <><div className={`regression-result ${report.regression_gate_passed ? "result-good" : "result-bad"}`}><div className="result-mark">{report.regression_gate_passed ? <Check size={21} /> : <AlertCircle size={21} />}</div><div><b>{report.regression_gate_passed ? "Regression gate passed" : "Regression gate failed"}</b><span>{isFixture ? "Bundled recorded evidence" : "Executed now by the synthetic regression endpoint"} · expectation: latest invoice is INV-009</span></div><span className="status">{report.regression_gate_passed ? "PASS" : "FAIL"}</span></div><div className="regression-grid"><RegressionCase title="Buggy selector" label="baseline · invoice-demo-v1" data={report.buggy} expectedPass={false} /><RegressionCase title="Corrected selector" label="fixed · invoice-demo-v2" data={report.fixed} expectedPass /></div><div className="panel safety-note"><ShieldCheck size={17} /><span>These cases run only the bundled C-104 synthetic graph. No provider, customer system, or external write is contacted.</span></div></>}
  </div>;
}

function configureInvoiceSchema(monaco: Parameters<NonNullable<React.ComponentProps<typeof Editor>["beforeMount"]>>[0]) {
  monaco.languages.json.jsonDefaults.setDiagnosticsOptions({ validate: true, schemas: [{ uri: "agentflight://schemas/invoice-list.json", fileMatch: ["*"], schema: { type: "array", minItems: 1, maxItems: 20, items: { type: "object", additionalProperties: false, required: ["id", "issued_at", "payment_status", "total"], properties: { id: { type: "string", pattern: "^INV-[0-9]{3}$" }, issued_at: { type: "string", format: "date" }, payment_status: { enum: ["paid", "pending", "failed"] }, total: { type: "number", exclusiveMinimum: 0, maximum: 1000000 } } } } }] });
}
function validateOverride(text: string) {
  const value: unknown = JSON.parse(text);
  if (!Array.isArray(value) || value.length < 1 || value.length > 20) throw new Error("Override must be an array containing 1–20 invoices.");
  const ids = new Set<string>();
  for (const [index, item] of value.entries()) {
    if (!item || typeof item !== "object") throw new Error(`Invoice ${index + 1} must be an object.`);
    const invoice = item as Record<string, unknown>;
    if (typeof invoice.id !== "string" || !/^INV-\d{3}$/.test(invoice.id)) throw new Error(`Invoice ${index + 1}: id must match INV-###.`);
    if (ids.has(invoice.id)) throw new Error(`Duplicate invoice ID ${invoice.id}.`);
    ids.add(invoice.id);
    if (typeof invoice.issued_at !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(invoice.issued_at) || Number.isNaN(Date.parse(invoice.issued_at))) throw new Error(`Invoice ${invoice.id}: issued_at must be a valid YYYY-MM-DD date.`);
    if (!(["paid", "pending", "failed"] as unknown[]).includes(invoice.payment_status)) throw new Error(`Invoice ${invoice.id}: payment_status is invalid.`);
    if (typeof invoice.total !== "number" || invoice.total <= 0 || invoice.total > 1_000_000) throw new Error(`Invoice ${invoice.id}: total must be between 0 and 1,000,000.`);
    if (Object.keys(invoice).some((key) => !["id", "issued_at", "payment_status", "total"].includes(key))) throw new Error(`Invoice ${invoice.id}: extra fields are not allowed.`);
  }
  return value as { id: string; issued_at: string; payment_status: "paid" | "pending" | "failed"; total: number }[];
}
function JobProgress({ job, loading, error, branchId }: { job?: ReplayJob; loading: boolean; error?: string; branchId: string }) {
  if (error) return <ErrorNote message={`Could not read durable job status: ${error}`} />;
  if (loading || !job) return <div className="job-progress"><LoaderCircle className="spin" size={16} /> Waiting for durable job status…</div>;
  return <div className={`job-progress job-${job.status}`}><span className="job-status-dot" /><div><b>Branch job {job.status}</b><span>{branchId} · attempt {job.attempt_count}/{job.max_attempts}{job.error ? ` · ${job.error}` : ""}</span>{job.status === "succeeded" && <span>Selected invoice: {String((job.result?.final_output as Record<string, unknown> | undefined)?.selected_invoice ? ((job.result?.final_output as Record<string, unknown>).selected_invoice as Record<string, unknown>).id : "—")}</span>}</div>{job.status === "succeeded" ? <Check size={16} /> : job.status === "failed" ? <AlertCircle size={16} /> : <LoaderCircle size={16} className="spin" />}</div>;
}
function BranchLineage({ mode, runId, branches, loading, createdBranchId, onExport }: { mode: Mode; runId: string; branches?: RunBranch[]; loading?: boolean; createdBranchId: string; onExport?: (branchId: string) => void }) {
  const items = mode === "fixture" ? [{ id: demo.source_run.branch_id, parent_branch_id: null, mode: "capture", job_status: null }, { id: demo.corrected_branch.branch_id, parent_branch_id: demo.corrected_branch.parent_branch_id, mode: "branch_replay", job_status: "succeeded" }] : branches ?? [];
  return <section className="panel lineage-panel"><div className="section-title"><div><h3>Branch lineage</h3><p>Immutable source history and checkpoint forks</p></div><GitBranch size={16} className="muted-icon" /></div>{loading ? <div className="loading-state"><LoaderCircle className="spin" /> Loading branch tree…</div> : <div className="lineage-list">{items.map((branch) => <div className={`lineage-row ${branch.id === createdBranchId ? "lineage-current" : ""}`} key={branch.id}><span className={`lineage-dot ${branch.parent_branch_id ? "branch-dot" : ""}`} /><div><b>{branch.parent_branch_id ? "Branch replay" : "Original run"}</b><code>{branch.id}</code><small>{branch.parent_branch_id ? `Forked from ${branch.parent_branch_id}` : "Immutable recorded source"}</small></div><span className="lineage-state">{branch.job_status ?? branch.mode}</span>{branch.job_status === "succeeded" && onExport && <button className="button button-quiet" onClick={() => onExport(branch.id)}><Download size={13} />Export fixture</button>}</div>)}{!items.length && <EmptyLine message={mode === "fixture" ? "Bundled lineage is unavailable." : `No branch records for ${runId}.`} />}</div>}</section>;
}
function FixtureBanner({ text }: { text: string }) { return <div className="mode-banner fixture-banner"><Sparkles size={16} /><div><b>Fixture browsing</b><span>{text.replace(/^Fixture browsing · /, "")}</span></div></div>; }
function ReplayFact({ label, value }: { label: string; value: string }) { return <div><span>{label}</span><code>{value}</code></div>; }
function JobStatusTag({ status }: { status: string }) { return <span className={`status job-tag-${status}`}><span />{status}</span>; }
function OutputCard({ title, branch, output, stateHash }: { title: string; branch: string; output: Record<string, unknown>; stateHash: string }) { const selected = output.selected_invoice as Record<string, unknown> | undefined; return <section className="panel output-card"><div className="output-card-head"><div><span className="eyebrow">{title}</span><code>{branch}</code></div><JobStatusTag status="completed" /></div><div className="output-answer">{String(output.answer ?? "Final answer not available")}</div><div className="invoice-summary"><span>Selected invoice</span><b>{String(selected?.id ?? "—")}</b><span>{String(selected?.issued_at ?? "")} · {String(selected?.payment_status ?? "")}</span></div><div className="hash-row"><span>State hash</span><code title={stateHash}>{stateHash.slice(0, 24)}…</code></div></section>; }
function DiffList({ title, items }: { title: string; items: { path: string; left: unknown; right: unknown }[] }) { return <div className="diff-section"><h4>{title} <span>{items.length}</span></h4>{items.length ? items.slice(0, 30).map((item) => <div className="diff-row" key={`${title}:${item.path}`}><code>{item.path}</code><span>{stringify(item.left)}</span><ArrowRight size={13} /><b>{stringify(item.right)}</b></div>) : <div className="no-diff"><Check size={14} />No differences</div>}</div>; }
function RegressionCase({ title, label, data, expectedPass }: { title: string; label: string; data: RegressionResult["buggy"]; expectedPass: boolean }) { return <section className="panel regression-case"><div><span className="eyebrow">{label}</span><h2>{title}</h2></div><div className="regression-selection"><span>Selected invoice</span><b>{data.selected_invoice}</b></div><div className="assertion-row"><span>Assertion: selection equals {data.expected_latest_invoice}</span><span className={`assertion ${data.assertion_passed ? "assert-pass" : "assert-fail"}`}>{data.assertion_passed ? "PASS" : "FAIL"}</span></div><p>{expectedPass ? "Fixed selector chooses the latest invoice by issue date." : "Expected failure: first-item selection chooses the older invoice."}</p><code className="hash-small">{data.final_state_hash}</code></section>; }
function ErrorNote({ message }: { message: string }) { return <div className="inline-error"><AlertCircle size={15} />{message}</div>; }
function EmptyLine({ message }: { message: string }) { return <div className="empty-line">{message}</div>; }
function isTerminal(status?: string) { return status === "succeeded" || status === "failed"; }
function stringify(value: unknown) { if (value === null || value === undefined) return "∅"; return typeof value === "string" ? value : JSON.stringify(value); }
async function downloadExport(runId: string, branchId: string) { try { const exported = await api.exportBranch(runId, branchId); const blob = new Blob([JSON.stringify(exported, null, 2)], { type: "application/json" }); const url = URL.createObjectURL(blob); const anchor = document.createElement("a"); anchor.href = url; anchor.download = `${branchId.replaceAll(":", "-")}.json`; anchor.click(); URL.revokeObjectURL(url); } catch (error) { window.alert(`Fixture export failed: ${error instanceof Error ? error.message : "unknown error"}`); } }
