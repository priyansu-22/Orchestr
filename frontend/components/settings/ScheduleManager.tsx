"use client";

import { useCallback, useEffect, useState } from "react";
import { ClockIcon, PlusIcon } from "@/components/icons";
import { Badge, Card, EmptyState, SectionHeader } from "@/components/ui";
import {
  ApiError,
  createSchedule,
  deleteSchedule,
  listSchedules,
  updateSchedule,
  type ScheduledJob,
} from "@/lib/api";

function fmt(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

export default function ScheduleManager() {
  const [jobs, setJobs] = useState<ScheduledJob[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [when, setWhen] = useState("");
  const [recurrence, setRecurrence] = useState("none");
  const [creating, setCreating] = useState(false);

  const load = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const res = await listSchedules();
      setJobs(res.schedules);
      setError(null);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not load schedules.");
    } finally {
      if (!silent) setLoading(false);
    }
  }, []);

  useEffect(() => {
    (async () => {
      await Promise.resolve();
      load();
    })();
  }, [load]);

  async function create() {
    if (!name.trim() || !when) return;
    setCreating(true);
    try {
      await createSchedule({
        name: name.trim(),
        kind: "reminder",
        run_at: new Date(when).toISOString(),
        recurrence: recurrence === "none" ? undefined : recurrence,
        payload: { text: name.trim() },
      });
      setName("");
      setWhen("");
      setRecurrence("none");
      await load(true);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not create schedule.");
    } finally {
      setCreating(false);
    }
  }

  async function toggle(job: ScheduledJob) {
    const next = job.status === "active" ? "paused" : "active";
    try {
      await updateSchedule(job.id, { status: next });
      await load(true);
    } catch {
      setError("Could not update schedule.");
    }
  }

  async function remove(job: ScheduledJob) {
    try {
      await deleteSchedule(job.id);
      setJobs((prev) => prev.filter((j) => j.id !== job.id));
    } catch {
      setError("Could not delete schedule.");
    }
  }

  const active = jobs.filter((j) => j.status === "active" || j.status === "paused");

  return (
    <Card className="p-5">
      <SectionHeader
        title="Scheduled workflows"
        subtitle="Reminders and recurring checks Orchestr runs for you"
      />

      {/* Create */}
      <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
        <label className="flex-1 text-xs text-zinc-500">
          Name / reminder text
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="e.g. Review weekly plan"
            className="mt-1 w-full rounded-lg border border-ink-700 bg-ink-850 px-3 py-2 text-sm text-zinc-200 placeholder:text-zinc-600 focus:border-accent-500/60 focus:outline-none"
          />
        </label>
        <label className="text-xs text-zinc-500">
          First run
          <input
            type="datetime-local"
            value={when}
            onChange={(e) => setWhen(e.target.value)}
            className="mt-1 block rounded-lg border border-ink-700 bg-ink-850 px-3 py-2 text-sm text-zinc-200 focus:border-accent-500/60 focus:outline-none"
          />
        </label>
        <label className="text-xs text-zinc-500">
          Repeat
          <select
            value={recurrence}
            onChange={(e) => setRecurrence(e.target.value)}
            className="mt-1 block rounded-lg border border-ink-700 bg-ink-850 px-3 py-2 text-sm text-zinc-200 focus:border-accent-500/60 focus:outline-none"
          >
            <option value="none">Once</option>
            <option value="daily">Daily</option>
            <option value="weekly">Weekly</option>
          </select>
        </label>
        <button
          onClick={create}
          disabled={!name.trim() || !when || creating}
          className="flex items-center justify-center gap-1.5 rounded-lg bg-accent-600 px-4 py-2 text-sm font-medium text-white hover:bg-accent-500 disabled:opacity-40"
        >
          <PlusIcon className="h-4 w-4" />
          Add
        </button>
      </div>

      {error && <p className="mt-3 text-xs text-rose-300">{error}</p>}

      {loading ? (
        <div className="mt-4 space-y-2">
          {[0, 1].map((i) => (
            <div key={i} className="h-12 animate-pulse rounded-xl bg-ink-900" />
          ))}
        </div>
      ) : active.length === 0 ? (
        <EmptyState
          icon={<ClockIcon className="h-5 w-5" />}
          title="No schedules"
          description="Schedule a reminder or recurring check above — or ask Orchestr in chat."
        />
      ) : (
        <ul className="mt-4 divide-y divide-ink-700/60">
          {active.map((j) => (
            <li key={j.id} className="flex flex-wrap items-center gap-3 py-3">
              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium text-zinc-200">{j.name}</p>
                <p className="mt-0.5 text-xs text-zinc-500">
                  {j.kind.replace(/_/g, " ")}
                  {j.recurrence ? ` · ${j.recurrence}` : ""} · next {fmt(j.next_run_at)}
                  {j.last_result ? ` · last: ${j.last_result.slice(0, 60)}` : ""}
                </p>
              </div>
              <Badge tone={j.status === "active" ? "emerald" : "zinc"}>{j.status}</Badge>
              <button
                onClick={() => toggle(j)}
                className="rounded-lg border border-ink-600 px-3 py-1 text-xs font-medium text-zinc-300 hover:bg-ink-800"
              >
                {j.status === "active" ? "Pause" : "Resume"}
              </button>
              <button
                onClick={() => remove(j)}
                className="rounded-lg px-2 py-1 text-xs text-zinc-600 hover:text-rose-300"
              >
                Delete
              </button>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
