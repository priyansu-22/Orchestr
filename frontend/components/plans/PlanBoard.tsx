"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { CheckIcon, PlansIcon, PlusIcon, ToolIcon } from "@/components/icons";
import { Badge, Card, EmptyState, SectionHeader } from "@/components/ui";
import { useByok } from "@/components/byok/ByokProvider";
import {
  ApiError,
  approveRequest,
  cancelPlan,
  createPlan,
  getPlan,
  listPlans,
  pausePlan,
  rejectRequest,
  resumePlan,
  retryPlan,
  startPlan,
  type ByokFields,
  type PlanDetail,
  type PlanStep,
  type PlanSummary,
} from "@/lib/api";

const statusTone: Record<string, "indigo" | "emerald" | "amber" | "rose" | "zinc"> = {
  pending: "zinc",
  planning: "indigo",
  running: "indigo",
  waiting_for_approval: "amber",
  paused: "amber",
  completed: "emerald",
  failed: "rose",
  cancelled: "zinc",
};

const stepTone: Record<string, "indigo" | "emerald" | "amber" | "rose" | "zinc"> = {
  pending: "zinc",
  running: "indigo",
  completed: "emerald",
  failed: "rose",
  skipped: "zinc",
};

function byokFields(byok: ReturnType<typeof useByok>): ByokFields | null {
  return byok.isConfigured
    ? { provider: byok.provider, model: byok.model, api_key: byok.apiKey }
    : null;
}

function errMsg(e: unknown): string {
  return e instanceof ApiError ? e.message : "Something went wrong.";
}

export default function PlanBoard() {
  const byok = useByok();
  const [plans, setPlans] = useState<PlanSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<PlanDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [goal, setGoal] = useState("");
  const [creating, setCreating] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const loadPlans = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const res = await listPlans();
      setPlans(res.plans);
      setError(null);
    } catch (e) {
      if (!silent) setError(errMsg(e));
    } finally {
      if (!silent) setLoading(false);
    }
  }, []);

  const loadDetail = useCallback(async (id: string) => {
    try {
      setDetail(await getPlan(id));
    } catch {
      setDetail(null);
    }
  }, []);

  useEffect(() => {
    (async () => {
      await Promise.resolve();
      loadPlans();
    })();
    pollRef.current = setInterval(() => {
      loadPlans(true);
      if (selectedId) loadDetail(selectedId);
    }, 5000);
    return () => {
      if (pollRef.current) clearInterval(pollRef.current);
    };
  }, [loadPlans, loadDetail, selectedId]);

  function select(id: string) {
    setSelectedId(id);
    loadDetail(id);
  }

  async function act(key: string, fn: () => Promise<unknown>) {
    setBusy(key);
    setError(null);
    try {
      await fn();
      await loadPlans(true);
      if (selectedId) await loadDetail(selectedId);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(null);
    }
  }

  async function handleCreate() {
    const g = goal.trim();
    const fields = byokFields(byok);
    if (!g || !fields) return;
    setCreating(true);
    setError(null);
    try {
      const plan = await createPlan(g, fields);
      setGoal("");
      await loadPlans(true);
      select(plan.id);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setCreating(false);
    }
  }

  const fields = byokFields(byok);

  return (
    <div className="space-y-6">
      {/* Create plan */}
      <Card className="p-5">
        <SectionHeader
          title="New plan"
          subtitle="Describe a goal — Orchestr will break it into executable steps"
        />
        <div className="flex flex-col gap-3 sm:flex-row">
          <input
            value={goal}
            onChange={(e) => setGoal(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && handleCreate()}
            placeholder='e.g. "Help me organize my week — finish my DSA assignment and prep for my COA exam"'
            className="min-w-0 flex-1 rounded-xl border border-ink-700 bg-ink-850 px-4 py-2.5 text-sm text-zinc-200 placeholder:text-zinc-600 focus:border-accent-500/60 focus:outline-none"
          />
          <button
            onClick={handleCreate}
            disabled={!goal.trim() || !fields || creating}
            className="flex shrink-0 items-center justify-center gap-2 rounded-xl bg-accent-600 px-5 py-2.5 text-sm font-medium text-white transition-colors hover:bg-accent-500 disabled:opacity-40"
          >
            <PlusIcon className="h-4 w-4" />
            {creating ? "Planning…" : "Create plan"}
          </button>
        </div>
        {!fields && (
          <p className="mt-2 text-xs text-zinc-500">
            Configure your API key in{" "}
            <Link href="/settings" className="text-accent-300 hover:text-accent-400">
              Settings
            </Link>{" "}
            to generate plans.
          </p>
        )}
      </Card>

      {error && (
        <p className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-2.5 text-sm text-rose-300">
          {error}
        </p>
      )}

      {/* Plan list + detail */}
      {loading && plans.length === 0 ? (
        <div className="grid gap-4 md:grid-cols-2">
          {[0, 1].map((i) => (
            <div key={i} className="h-36 animate-pulse rounded-2xl bg-ink-900" />
          ))}
        </div>
      ) : plans.length === 0 ? (
        <EmptyState
          icon={<PlansIcon className="h-5 w-5" />}
          title="No plans yet"
          description="Create a plan above, or ask Orchestr in chat to plan something for you."
          action={
            <Link href="/chat" className="mt-1 text-sm font-medium text-accent-300 hover:text-accent-400">
              Open chat →
            </Link>
          }
        />
      ) : (
        <div className="grid gap-6 lg:grid-cols-5">
          <div className="space-y-3 lg:col-span-2">
            {plans.map((p) => (
              <Card
                key={p.id}
                className={`cursor-pointer p-4 transition-colors ${
                  selectedId === p.id ? "border-accent-500/50" : "hover:border-ink-600"
                }`}
              >
                <button onClick={() => select(p.id)} className="w-full text-left">
                  <div className="flex items-start justify-between gap-3">
                    <h3 className="font-medium text-zinc-100">{p.title}</h3>
                    <Badge tone={statusTone[p.status] ?? "zinc"}>{p.status.replace(/_/g, " ")}</Badge>
                  </div>
                  <p className="mt-1 text-xs text-zinc-500">
                    {p.steps_completed}/{p.steps_total} steps
                    {p.steps_failed > 0 && ` · ${p.steps_failed} failed`}
                  </p>
                  <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-ink-700">
                    <div
                      className="h-full rounded-full bg-accent-500 transition-all"
                      style={{
                        width: `${p.steps_total ? (p.steps_completed / p.steps_total) * 100 : 0}%`,
                      }}
                    />
                  </div>
                </button>
              </Card>
            ))}
          </div>

          <div className="lg:col-span-3">
            {!detail ? (
              <EmptyState
                icon={<PlansIcon className="h-5 w-5" />}
                title="Select a plan"
                description="Choose a plan to see its steps, progress, and pending approvals."
              />
            ) : (
              <PlanDetailView
                detail={detail}
                busy={busy}
                fields={fields}
                act={act}
              />
            )}
          </div>
        </div>
      )}
    </div>
  );
}

function PlanDetailView({
  detail,
  busy,
  fields,
  act,
}: {
  detail: PlanDetail;
  busy: string | null;
  fields: ByokFields | null;
  act: (key: string, fn: () => Promise<unknown>) => Promise<void>;
}) {
  const needsByok = ["running", "paused", "failed", "pending", "waiting_for_approval"].includes(
    detail.status,
  );
  const pendingApprovals = detail.pending_approvals ?? [];

  return (
    <Card className="p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-lg font-semibold text-zinc-100">{detail.title}</h2>
            <Badge tone={statusTone[detail.status] ?? "zinc"}>
              {detail.status.replace(/_/g, " ")}
            </Badge>
          </div>
          {detail.description && (
            <p className="mt-1 text-sm text-zinc-400">{detail.description}</p>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          {detail.status === "pending" && (
            <ControlButton
              label="Start"
              disabled={!fields || busy !== null}
              onClick={() => fields && act("start", () => startPlan(detail.id, fields))}
            />
          )}
          {detail.status === "running" && (
            <ControlButton
              label="Pause"
              disabled={busy !== null}
              onClick={() => act("pause", () => pausePlan(detail.id))}
            />
          )}
          {["paused", "failed", "waiting_for_approval"].includes(detail.status) && (
            <ControlButton
              label="Resume"
              disabled={!fields || busy !== null}
              onClick={() => fields && act("resume", () => resumePlan(detail.id, fields))}
            />
          )}
          {detail.steps_failed > 0 && (
            <ControlButton
              label="Retry failed"
              disabled={!fields || busy !== null}
              onClick={() => fields && act("retry", () => retryPlan(detail.id, fields))}
            />
          )}
          {!["completed", "cancelled"].includes(detail.status) && (
            <ControlButton
              label="Cancel"
              danger
              disabled={busy !== null}
              onClick={() => act("cancel", () => cancelPlan(detail.id))}
            />
          )}
        </div>
      </div>

      {needsByok && !fields && (
        <p className="mt-3 rounded-lg border border-amber-500/30 bg-amber-500/10 px-3.5 py-2 text-xs text-amber-300">
          Execution needs your API key — configure it in{" "}
          <Link href="/settings" className="font-medium underline">
            Settings
          </Link>
          .
        </p>
      )}

      {/* Pending approvals */}
      {pendingApprovals.length > 0 && (
        <div className="mt-4 space-y-2">
          {pendingApprovals.map((a) => (
            <div
              key={a.id}
              className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-3"
            >
              <div className="flex items-center gap-2 text-sm">
                <ToolIcon className="h-4 w-4 text-amber-300" />
                <span className="font-medium text-amber-200">Approval needed</span>
                <span className="text-amber-200/80">
                  {a.tool_name.replace(/_/g, " ")}
                  {a.arguments?.title ? ` — "${String(a.arguments.title)}"` : ""}
                </span>
              </div>
              <div className="flex gap-2">
                <button
                  disabled={!fields || busy !== null}
                  onClick={() => fields && act(`ap-${a.id}`, () => approveRequest(a.id, fields))}
                  className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-500 disabled:opacity-40"
                >
                  Approve
                </button>
                <button
                  disabled={!fields || busy !== null}
                  onClick={() => fields && act(`rj-${a.id}`, () => rejectRequest(a.id, fields))}
                  className="rounded-lg border border-rose-500/40 px-3 py-1.5 text-xs font-medium text-rose-300 hover:bg-rose-500/10 disabled:opacity-40"
                >
                  Reject
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Steps */}
      <div className="mt-5">
        <SectionHeader title="Steps" subtitle={`${detail.steps_completed}/${detail.steps_total} completed`} />
        <ol className="space-y-2">
          {detail.steps.map((s) => (
            <StepRow key={s.id} step={s} />
          ))}
        </ol>
      </div>
    </Card>
  );
}

function ControlButton({
  label,
  onClick,
  disabled,
  danger,
}: {
  label: string;
  onClick: () => void;
  disabled?: boolean;
  danger?: boolean;
}) {
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      className={`rounded-lg px-3.5 py-1.5 text-sm font-medium transition-colors disabled:opacity-40 ${
        danger
          ? "border border-rose-500/40 text-rose-300 hover:bg-rose-500/10"
          : "bg-ink-800 text-zinc-200 hover:bg-ink-700"
      }`}
    >
      {label}
    </button>
  );
}

function StepRow({ step }: { step: PlanStep }) {
  const [open, setOpen] = useState(false);
  return (
    <li className="rounded-xl border border-ink-700/60 bg-ink-850">
      <button
        onClick={() => setOpen((o) => !o)}
        className="flex w-full items-center gap-3 px-4 py-3 text-left"
      >
        <span
          className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-[11px] font-semibold ${
            step.status === "completed"
              ? "bg-emerald-500/15 text-emerald-300"
              : step.status === "failed"
                ? "bg-rose-500/15 text-rose-300"
                : step.status === "running"
                  ? "bg-accent-500/15 text-accent-300"
                  : "bg-ink-700 text-zinc-400"
          }`}
        >
          {step.status === "completed" ? <CheckIcon className="h-3.5 w-3.5" /> : step.step_order + 1}
        </span>
        <span className={`flex-1 text-sm ${step.status === "completed" ? "text-zinc-400" : "text-zinc-200"}`}>
          {step.description}
        </span>
        {step.tool_name && (
          <span className="hidden text-[11px] text-zinc-600 sm:inline">{step.tool_name.replace(/_/g, " ")}</span>
        )}
        <Badge tone={stepTone[step.status] ?? "zinc"}>{step.status}</Badge>
      </button>
      {open && (step.result || step.error) && (
        <div className="border-t border-ink-700/60 px-4 py-3">
          {step.result && <p className="text-sm text-zinc-300">{step.result}</p>}
          {step.error && <p className="text-sm text-rose-300">{step.error}</p>}
        </div>
      )}
    </li>
  );
}
