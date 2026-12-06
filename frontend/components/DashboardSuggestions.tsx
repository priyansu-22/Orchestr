"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { SparkleIcon } from "@/components/icons";
import { Card, SectionHeader } from "@/components/ui";
import {
  acceptSuggestion,
  dismissSuggestion,
  listSuggestions,
  type AppNotification,
} from "@/lib/api";

export default function DashboardSuggestions() {
  const [items, setItems] = useState<AppNotification[]>([]);

  const load = useCallback(async () => {
    try {
      const res = await listSuggestions();
      setItems(res.suggestions.filter((s) => s.status === "unread" || s.status === "read").slice(0, 3));
    } catch {
      setItems([]);
    }
  }, []);

  useEffect(() => {
    (async () => {
      await Promise.resolve();
      load();
    })();
  }, [load]);

  if (items.length === 0) return null;

  async function act(id: string, fn: (id: string) => Promise<unknown>) {
    try {
      await fn(id);
      setItems((prev) => prev.filter((s) => s.id !== id));
    } catch {
      /* keep item */
    }
  }

  return (
    <Card className="p-5">
      <SectionHeader
        title="Proactive suggestions"
        subtitle="Opportunities Orchestr spotted in your plans and tasks"
        action={<Link href="/activity" className="text-sm font-medium text-accent-300 hover:text-accent-400">Activity</Link>}
      />
      <ul className="space-y-3">
        {items.map((s) => (
          <li
            key={s.id}
            className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-ink-700/60 bg-ink-850 px-4 py-3"
          >
            <div className="flex min-w-0 items-start gap-3">
              <SparkleIcon className="mt-0.5 h-4 w-4 shrink-0 text-accent-300" />
              <div className="min-w-0">
                <p className="text-sm font-medium text-zinc-200">{s.title}</p>
                <p className="mt-0.5 line-clamp-2 text-xs text-zinc-500">{s.body}</p>
              </div>
            </div>
            <div className="flex shrink-0 gap-2">
              <button
                onClick={() => act(s.id, acceptSuggestion)}
                className="rounded-lg bg-emerald-600/80 px-2.5 py-1 text-xs font-medium text-white hover:bg-emerald-500"
              >
                Accept
              </button>
              <button
                onClick={() => act(s.id, dismissSuggestion)}
                className="rounded-lg border border-ink-600 px-2.5 py-1 text-xs font-medium text-zinc-400 hover:bg-ink-800"
              >
                Dismiss
              </button>
            </div>
          </li>
        ))}
      </ul>
    </Card>
  );
}
