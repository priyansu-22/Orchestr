"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { CheckIcon, PlusIcon, TasksIcon } from "@/components/icons";
import { Badge, Card, EmptyState } from "@/components/ui";
import {
  ApiError,
  createBackendTask,
  deleteBackendTask,
  listBackendTasks,
  updateBackendTask,
  type BackendTask,
} from "@/lib/api";

const filters = [
  { key: "all", label: "All" },
  { key: "todo", label: "To do" },
  { key: "in_progress", label: "In progress" },
  { key: "done", label: "Done" },
] as const;

export default function TaskBoard() {
  const [items, setItems] = useState<BackendTask[]>([]);
  const [filter, setFilter] = useState<string>("all");
  const [draft, setDraft] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await listBackendTasks();
      setItems(res.tasks);
    } catch (e) {
      setError(
        e instanceof ApiError && e.code === "database_unavailable"
          ? "Database is not reachable. Start PostgreSQL and try again."
          : "Could not load tasks.",
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    (async () => {
      await Promise.resolve();
      load();
    })();
  }, [load]);

  const visible = useMemo(
    () => items.filter((t) => filter === "all" || t.status === filter),
    [items, filter],
  );

  const counts = useMemo(() => {
    const c: Record<string, number> = { all: items.length, todo: 0, in_progress: 0, done: 0 };
    for (const t of items) c[t.status] = (c[t.status] ?? 0) + 1;
    return c;
  }, [items]);

  async function toggle(task: BackendTask) {
    const next = task.status === "done" ? "todo" : "done";
    setItems((prev) => prev.map((t) => (t.id === task.id ? { ...t, status: next } : t)));
    try {
      await updateBackendTask(task.id, { status: next });
    } catch {
      setItems((prev) => prev.map((t) => (t.id === task.id ? task : t)));
      setError("Could not update task.");
    }
  }

  async function addTask() {
    const title = draft.trim();
    if (!title) return;
    try {
      const task = await createBackendTask(title);
      setItems((prev) => [task, ...prev]);
      setDraft("");
    } catch {
      setError("Could not create task.");
    }
  }

  async function remove(task: BackendTask) {
    setItems((prev) => prev.filter((t) => t.id !== task.id));
    try {
      await deleteBackendTask(task.id);
    } catch {
      setItems((prev) => [task, ...prev]);
      setError("Could not delete task.");
    }
  }

  if (loading) {
    return (
      <div className="space-y-3">
        {[0, 1, 2].map((i) => (
          <div key={i} className="h-20 animate-pulse rounded-2xl bg-ink-900" />
        ))}
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {/* Add task */}
      <Card className="flex items-center gap-2 p-2">
        <input
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && addTask()}
          placeholder="Add a task…"
          className="min-w-0 flex-1 rounded-lg bg-transparent px-3 py-2 text-sm text-zinc-200 placeholder:text-zinc-600 focus:outline-none"
        />
        <button
          onClick={addTask}
          disabled={!draft.trim()}
          className="flex items-center gap-1.5 rounded-lg bg-accent-600 px-3.5 py-2 text-sm font-medium text-white transition-colors hover:bg-accent-500 disabled:opacity-40"
        >
          <PlusIcon className="h-4 w-4" />
          Add
        </button>
      </Card>

      {error && (
        <p className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-2.5 text-sm text-rose-300">
          {error}{" "}
          <button onClick={load} className="font-medium underline">
            Retry
          </button>
        </p>
      )}

      {/* Filters */}
      <div className="flex gap-2">
        {filters.map(({ key, label }) => (
          <button
            key={key}
            onClick={() => setFilter(key)}
            className={`rounded-full px-3.5 py-1.5 text-sm font-medium transition-colors ${
              filter === key
                ? "bg-ink-800 text-zinc-100 ring-1 ring-ink-600"
                : "text-zinc-400 hover:bg-ink-800/60 hover:text-zinc-200"
            }`}
          >
            {label}
            <span className="ml-1.5 text-xs text-zinc-500">{counts[key] ?? 0}</span>
          </button>
        ))}
      </div>

      {/* List */}
      {visible.length === 0 ? (
        <EmptyState
          icon={<TasksIcon className="h-5 w-5" />}
          title={items.length === 0 ? "No tasks yet" : "No tasks in this filter"}
          description={
            items.length === 0
              ? "Add a task above — or ask Orchestr in chat to create one for you."
              : "Try a different filter."
          }
        />
      ) : (
        <Card className="divide-y divide-ink-700/60">
          {visible.map((task) => {
            const done = task.status === "done";
            return (
              <div key={task.id} className="group flex items-start gap-3 px-4 py-3.5 sm:px-5">
                <button
                  onClick={() => toggle(task)}
                  aria-label={done ? "Mark as not done" : "Mark as done"}
                  className={`mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-md border transition-colors ${
                    done
                      ? "border-accent-500 bg-accent-600 text-white"
                      : "border-ink-600 bg-ink-850 hover:border-accent-500/60"
                  }`}
                >
                  {done && <CheckIcon className="h-3.5 w-3.5" />}
                </button>
                <div className="min-w-0 flex-1">
                  <p className={`text-sm font-medium ${done ? "text-zinc-500 line-through" : "text-zinc-200"}`}>
                    {task.title}
                  </p>
                </div>
                <div className="flex shrink-0 items-center gap-2">
                  {task.status !== "done" && task.status !== "todo" && (
                    <Badge tone="indigo">{task.status.replace("_", " ")}</Badge>
                  )}
                  <button
                    onClick={() => remove(task)}
                    className="rounded-md px-2 py-1 text-xs text-zinc-600 opacity-0 transition-opacity hover:text-rose-300 group-hover:opacity-100"
                    aria-label="Delete task"
                  >
                    Delete
                  </button>
                </div>
              </div>
            );
          })}
        </Card>
      )}
    </div>
  );
}
