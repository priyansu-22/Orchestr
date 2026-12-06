"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { MemoryIcon } from "@/components/icons";
import { Badge, Card, EmptyState } from "@/components/ui";
import {
  ApiError,
  deleteMemory,
  listMemories,
  updateMemory,
  type Memory,
} from "@/lib/api";

const CATEGORIES = [
  { key: "all", label: "All" },
  { key: "profile", label: "Profile" },
  { key: "episodic", label: "Episodic" },
  { key: "semantic", label: "Semantic" },
  { key: "procedural", label: "Procedural" },
] as const;

const categoryTone: Record<string, "indigo" | "emerald" | "amber" | "rose"> = {
  profile: "indigo",
  episodic: "amber",
  semantic: "emerald",
  procedural: "rose",
};

function timeAgo(iso: string | null): string {
  if (!iso) return "";
  const diff = Date.now() - new Date(iso).getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  return `${Math.floor(hrs / 24)}d ago`;
}

export default function MemoryBrowser() {
  const [memories, setMemories] = useState<Memory[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [category, setCategory] = useState<string>("all");
  const [query, setQuery] = useState("");
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await listMemories({ status: "active", limit: 200 });
      setMemories(res.memories);
    } catch (e) {
      setError(
        e instanceof ApiError && e.code === "database_unavailable"
          ? "Database is not reachable. Start PostgreSQL and try again."
          : "Could not load memories.",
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

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    return memories.filter((m) => {
      if (category !== "all" && m.category !== category) return false;
      if (q && !m.content.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [memories, category, query]);

  function toggleExpand(m: Memory) {
    if (expandedId === m.id) {
      setExpandedId(null);
      return;
    }
    setExpandedId(m.id);
    setDraft(m.content);
  }

  async function save(m: Memory) {
    const content = draft.trim();
    if (!content || content === m.content) {
      setExpandedId(null);
      return;
    }
    setSaving(true);
    try {
      const updated = await updateMemory(m.id, { content });
      setMemories((prev) => prev.map((x) => (x.id === m.id ? updated : x)));
      setExpandedId(null);
    } catch {
      setError("Could not save memory.");
    } finally {
      setSaving(false);
    }
  }

  async function remove(m: Memory) {
    if (!window.confirm(`Delete this memory?\n\n"${m.content.slice(0, 120)}"`)) return;
    try {
      await deleteMemory(m.id);
      setMemories((prev) => prev.filter((x) => x.id !== m.id));
      if (expandedId === m.id) setExpandedId(null);
    } catch {
      setError("Could not delete memory.");
    }
  }

  if (loading) {
    return (
      <div className="space-y-3">
        {[0, 1, 2].map((i) => (
          <div key={i} className="h-24 animate-pulse rounded-2xl bg-ink-900" />
        ))}
      </div>
    );
  }

  if (error) {
    return (
      <EmptyState
        icon={<MemoryIcon className="h-5 w-5" />}
        title="Memory unavailable"
        description={error}
        action={
          <button
            onClick={load}
            className="mt-1 text-sm font-medium text-accent-300 hover:text-accent-400"
          >
            Retry
          </button>
        }
      />
    );
  }

  return (
    <div className="space-y-4">
      {/* Filters */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search memories…"
          className="w-full rounded-xl border border-ink-700 bg-ink-900 px-4 py-2.5 text-sm text-zinc-200 placeholder:text-zinc-600 focus:border-accent-500/60 focus:outline-none sm:max-w-xs"
        />
        <div className="flex flex-wrap gap-2">
          {CATEGORIES.map(({ key, label }) => (
            <button
              key={key}
              onClick={() => setCategory(key)}
              className={`rounded-full px-3.5 py-1.5 text-sm font-medium transition-colors ${
                category === key
                  ? "bg-ink-800 text-zinc-100 ring-1 ring-ink-600"
                  : "text-zinc-400 hover:bg-ink-800/60 hover:text-zinc-200"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {visible.length === 0 ? (
        <EmptyState
          icon={<MemoryIcon className="h-5 w-5" />}
          title={memories.length === 0 ? "No memories yet" : "No matches"}
          description={
            memories.length === 0
              ? "Orchestr extracts useful facts, preferences, and decisions from your conversations automatically."
              : "Try a different search or category."
          }
          action={
            memories.length === 0 ? (
              <Link
                href="/chat"
                className="mt-1 text-sm font-medium text-accent-300 hover:text-accent-400"
              >
                Start a conversation →
              </Link>
            ) : undefined
          }
        />
      ) : (
        <div className="space-y-3">
          {visible.map((m) => {
            const expanded = expandedId === m.id;
            return (
              <Card key={m.id} className="p-4">
                <button
                  onClick={() => toggleExpand(m)}
                  className="flex w-full items-start justify-between gap-3 text-left"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge tone={categoryTone[m.category] ?? "zinc"}>{m.category}</Badge>
                      <span className="text-[11px] text-zinc-600">
                        {m.source === "inferred" ? "inferred" : "explicit"} ·{" "}
                        {timeAgo(m.updated_at)}
                      </span>
                    </div>
                    <p
                      className={`mt-2 text-sm leading-relaxed text-zinc-200 ${
                        expanded ? "" : "line-clamp-2"
                      }`}
                    >
                      {m.content}
                    </p>
                  </div>
                  <span className="mt-1 shrink-0 text-xs text-zinc-600">
                    {expanded ? "Close" : "Edit"}
                  </span>
                </button>

                {!expanded && (
                  <div className="mt-3 flex gap-4 text-[11px] text-zinc-500">
                    <span>Importance {Math.round(m.importance * 100)}%</span>
                    <span>Confidence {Math.round(m.confidence * 100)}%</span>
                  </div>
                )}

                {expanded && (
                  <div className="mt-3 space-y-3 border-t border-ink-700/60 pt-3">
                    <textarea
                      value={draft}
                      onChange={(e) => setDraft(e.target.value)}
                      rows={3}
                      className="w-full rounded-xl border border-ink-700 bg-ink-850 px-3.5 py-2.5 text-sm text-zinc-200 focus:border-accent-500/60 focus:outline-none"
                    />
                    <div className="flex items-center gap-4 text-[11px] text-zinc-500">
                      <label className="flex items-center gap-2">
                        Importance
                        <input
                          type="range"
                          min={0}
                          max={100}
                          value={Math.round(m.importance * 100)}
                          onChange={(e) =>
                            updateMemory(m.id, {
                              importance: Number(e.target.value) / 100,
                            }).then((u) =>
                              setMemories((p) => p.map((x) => (x.id === m.id ? u : x))),
                            )
                          }
                          className="w-24 accent-accent-500"
                        />
                      </label>
                      <label className="flex items-center gap-2">
                        Confidence
                        <input
                          type="range"
                          min={0}
                          max={100}
                          value={Math.round(m.confidence * 100)}
                          onChange={(e) =>
                            updateMemory(m.id, {
                              confidence: Number(e.target.value) / 100,
                            }).then((u) =>
                              setMemories((p) => p.map((x) => (x.id === m.id ? u : x))),
                            )
                          }
                          className="w-24 accent-accent-500"
                        />
                      </label>
                    </div>
                    <div className="flex gap-2">
                      <button
                        onClick={() => save(m)}
                        disabled={saving}
                        className="rounded-lg bg-accent-600 px-3.5 py-1.5 text-sm font-medium text-white hover:bg-accent-500 disabled:opacity-40"
                      >
                        {saving ? "Saving…" : "Save"}
                      </button>
                      <button
                        onClick={() => remove(m)}
                        className="rounded-lg border border-rose-500/40 px-3.5 py-1.5 text-sm font-medium text-rose-300 hover:bg-rose-500/10"
                      >
                        Delete
                      </button>
                    </div>
                  </div>
                )}
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
