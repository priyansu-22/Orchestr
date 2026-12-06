"use client";

import { useEffect, useState } from "react";
import { ApiError, getPrefs, putPrefs } from "@/lib/api";

export default function AutoMemoryToggle() {
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getPrefs()
      .then((p) => setEnabled(p.auto_memory))
      .catch(() => setError("Could not load memory settings."));
  }, []);

  async function toggle() {
    if (enabled === null || saving) return;
    const next = !enabled;
    setSaving(true);
    setError(null);
    try {
      const res = await putPrefs({ auto_memory: next });
      setEnabled(res.auto_memory);
    } catch (e) {
      setError(
        e instanceof ApiError && e.code === "database_unavailable"
          ? "Database is not reachable."
          : "Could not save preference.",
      );
    } finally {
      setSaving(false);
    }
  }

  return (
    <div>
      <div className="flex items-center justify-between gap-4">
        <div>
          <p className="text-sm font-medium text-zinc-200">Automatic memory extraction</p>
          <p className="mt-0.5 text-xs text-zinc-500">
            Orchestr saves useful facts, preferences, and decisions from your
            conversations. Turn off to keep chats ephemeral.
          </p>
        </div>
        <button
          role="switch"
          aria-checked={enabled ?? false}
          aria-label="Automatic memory extraction"
          onClick={toggle}
          disabled={enabled === null || saving}
          className={`relative h-6 w-11 shrink-0 rounded-full transition-colors disabled:opacity-50 ${
            enabled ? "bg-accent-600" : "bg-ink-600"
          }`}
        >
          <span
            className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-transform ${
              enabled ? "translate-x-[22px]" : "translate-x-0.5"
            }`}
          />
        </button>
      </div>
      {error && <p className="mt-2 text-xs text-amber-300">{error}</p>}
    </div>
  );
}
