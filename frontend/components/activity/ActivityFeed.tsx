"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { ActivityIcon } from "@/components/icons";
import { Badge, Card, EmptyState } from "@/components/ui";
import {
  ApiError,
  acceptSuggestion,
  dismissNotification,
  dismissSuggestion,
  listNotifications,
  markAllNotificationsRead,
  markNotificationRead,
  type AppNotification,
} from "@/lib/api";

const typeTone: Record<string, "indigo" | "emerald" | "amber" | "rose" | "zinc"> = {
  suggestion: "indigo",
  info: "zinc",
  alert: "amber",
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

export default function ActivityFeed() {
  const [items, setItems] = useState<AppNotification[]>([]);
  const [filter, setFilter] = useState<"all" | "unread">("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const res = await listNotifications();
      setItems(res.notifications);
      setError(null);
    } catch (e) {
      setError(
        e instanceof ApiError && e.code === "database_unavailable"
          ? "Database is not reachable."
          : "Could not load activity.",
      );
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

  const visible = items.filter(
    (n) => filter === "all" || n.status === "unread",
  );
  const unreadCount = items.filter((n) => n.status === "unread").length;

  async function act(fn: () => Promise<unknown>) {
    try {
      await fn();
      await load(true);
    } catch {
      setError("Action failed.");
    }
  }

  async function readAll() {
    await act(() => markAllNotificationsRead());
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
      <div className="flex items-center justify-between gap-3">
        <div className="flex gap-2">
          {(["all", "unread"] as const).map((f) => (
            <button
              key={f}
              onClick={() => setFilter(f)}
              className={`rounded-full px-3.5 py-1.5 text-sm font-medium transition-colors ${
                filter === f
                  ? "bg-ink-800 text-zinc-100 ring-1 ring-ink-600"
                  : "text-zinc-400 hover:bg-ink-800/60 hover:text-zinc-200"
              }`}
            >
              {f === "all" ? "All" : `Unread${unreadCount ? ` (${unreadCount})` : ""}`}
            </button>
          ))}
        </div>
        {unreadCount > 0 && (
          <button
            onClick={readAll}
            className="text-sm font-medium text-accent-300 hover:text-accent-400"
          >
            Mark all read
          </button>
        )}
      </div>

      {error && <p className="text-sm text-rose-300">{error}</p>}

      {visible.length === 0 ? (
        <EmptyState
          icon={<ActivityIcon className="h-5 w-5" />}
          title={items.length === 0 ? "No activity yet" : "Nothing unread"}
          description={
            items.length === 0
              ? "Suggestions, reminders, and workflow updates will appear here."
              : "You're all caught up."
          }
        />
      ) : (
        <Card className="divide-y divide-ink-700/60">
          {visible.map((n) => {
            const isSuggestion = n.type === "suggestion" &&
              (n.status === "unread" || n.status === "read");
            return (
              <div
                key={n.id}
                className={`flex items-start gap-3 px-4 py-3.5 sm:px-5 ${
                  n.status === "unread" ? "bg-accent-500/[0.03]" : ""
                }`}
              >
                <span
                  className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${
                    n.status === "unread" ? "bg-accent-400" : "bg-ink-700"
                  }`}
                />
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone={typeTone[n.type] ?? "zinc"}>{n.type}</Badge>
                    <span className="text-sm font-medium text-zinc-200">{n.title}</span>
                  </div>
                  {n.body && (
                    <p className="mt-1 text-sm leading-relaxed text-zinc-400">{n.body}</p>
                  )}
                  <p className="mt-1 text-xs text-zinc-600">{timeAgo(n.created_at)}</p>
                </div>
                <div className="flex shrink-0 items-center gap-1.5">
                  {isSuggestion && (
                    <>
                      <button
                        onClick={() => act(() => acceptSuggestion(n.id))}
                        className="rounded-lg bg-emerald-600/80 px-2.5 py-1 text-xs font-medium text-white hover:bg-emerald-500"
                      >
                        Accept
                      </button>
                      <button
                        onClick={() => act(() => dismissSuggestion(n.id))}
                        className="rounded-lg border border-ink-600 px-2.5 py-1 text-xs font-medium text-zinc-400 hover:bg-ink-800"
                      >
                        Dismiss
                      </button>
                    </>
                  )}
                  {n.ref_id && n.type !== "suggestion" && (
                    <Link
                      href="/plans"
                      className="rounded-lg border border-ink-600 px-2.5 py-1 text-xs font-medium text-zinc-400 hover:bg-ink-800"
                    >
                      View
                    </Link>
                  )}
                  {n.status === "unread" && !isSuggestion && (
                    <button
                      onClick={() => act(() => markNotificationRead(n.id))}
                      className="rounded-lg border border-ink-600 px-2.5 py-1 text-xs font-medium text-zinc-400 hover:bg-ink-800"
                    >
                      Mark read
                    </button>
                  )}
                  {n.status !== "dismissed" && (
                    <button
                      onClick={() => act(() => dismissNotification(n.id))}
                      className="rounded-lg px-2 py-1 text-xs text-zinc-600 hover:text-rose-300"
                      aria-label="Dismiss"
                    >
                      ✕
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </Card>
      )}
    </div>
  );
}
