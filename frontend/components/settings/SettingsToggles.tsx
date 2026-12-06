"use client";

import { useState } from "react";

const prefs = [
  {
    key: "proactive",
    label: "Proactive briefings",
    description: "Orchestr summarizes your day and flags issues before you ask.",
    defaultOn: true,
  },
  {
    key: "confirm",
    label: "Confirm before acting",
    description: "Ask before sending messages, booking, or spending money.",
    defaultOn: true,
  },
  {
    key: "memory",
    label: "Learn from conversations",
    description: "Remember preferences and facts to personalize responses.",
    defaultOn: true,
  },
  {
    key: "quiet",
    label: "Quiet hours",
    description: "No notifications between 10 PM and 7 AM.",
    defaultOn: false,
  },
];

export default function SettingsToggles() {
  const [state, setState] = useState<Record<string, boolean>>(() =>
    Object.fromEntries(prefs.map((p) => [p.key, p.defaultOn])),
  );

  return (
    <ul className="divide-y divide-ink-700/60">
      {prefs.map((pref) => (
        <li key={pref.key} className="flex items-center justify-between gap-4 py-4 first:pt-0 last:pb-0">
          <div>
            <p className="text-sm font-medium text-zinc-200">{pref.label}</p>
            <p className="mt-0.5 text-xs text-zinc-500">{pref.description}</p>
          </div>
          <button
            role="switch"
            aria-checked={state[pref.key]}
            aria-label={pref.label}
            onClick={() => setState((s) => ({ ...s, [pref.key]: !s[pref.key] }))}
            className={`relative h-6 w-11 shrink-0 rounded-full transition-colors ${
              state[pref.key] ? "bg-accent-600" : "bg-ink-600"
            }`}
          >
            <span
              className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-transform ${
                state[pref.key] ? "translate-x-[22px]" : "translate-x-0.5"
              }`}
            />
          </button>
        </li>
      ))}
    </ul>
  );
}
