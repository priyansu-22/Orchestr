"use client";

import { useEffect, useState } from "react";
import { getPrefs, putPrefs, type SessionPrefs } from "@/lib/api";

function PrefToggle({
  label,
  description,
  value,
  disabled,
  onChange,
}: {
  label: string;
  description: string;
  value: boolean;
  disabled: boolean;
  onChange: (v: boolean) => void;
}) {
  return (
    <div className="flex items-center justify-between gap-4">
      <div>
        <p className="text-sm font-medium text-zinc-200">{label}</p>
        <p className="mt-0.5 text-xs text-zinc-500">{description}</p>
      </div>
      <button
        role="switch"
        aria-checked={value}
        aria-label={label}
        disabled={disabled}
        onClick={() => onChange(!value)}
        className={`relative h-6 w-11 shrink-0 rounded-full transition-colors disabled:opacity-50 ${
          value ? "bg-accent-600" : "bg-ink-600"
        }`}
      >
        <span
          className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-transform ${
            value ? "translate-x-[22px]" : "translate-x-0.5"
          }`}
        />
      </button>
    </div>
  );
}

export default function ProactiveSettings() {
  const [prefs, setPrefs] = useState<SessionPrefs | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getPrefs()
      .then(setPrefs)
      .catch(() => setError("Could not load preferences."));
  }, []);

  async function update(patch: Partial<SessionPrefs>) {
    if (!prefs) return;
    const optimistic = { ...prefs, ...patch };
    setPrefs(optimistic);
    try {
      setPrefs(await putPrefs(patch));
    } catch {
      setPrefs(prefs);
      setError("Could not save preference.");
    }
  }

  if (!prefs) {
    return error ? <p className="text-xs text-amber-300">{error}</p> : null;
  }

  return (
    <div className="space-y-5">
      <PrefToggle
        label="Proactive suggestions"
        description="Orchestr scans your plans and tasks for deadlines, stalls, and conflicts."
        value={prefs.proactive_enabled}
        disabled={false}
        onChange={(v) => update({ proactive_enabled: v })}
      />
      <PrefToggle
        label="Notifications"
        description="Persist reminders, alerts, and scheduled workflow results."
        value={prefs.notifications_enabled}
        disabled={false}
        onChange={(v) => update({ notifications_enabled: v })}
      />
      {error && <p className="text-xs text-amber-300">{error}</p>}
    </div>
  );
}
