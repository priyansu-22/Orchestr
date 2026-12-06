"use client";

import { useEffect, useState } from "react";
import { useByok } from "@/components/byok/ByokProvider";
import { ApiError, fetchProviders, testApiKey, type ProviderInfo } from "@/lib/api";

type TestState =
  | { status: "idle" }
  | { status: "testing" }
  | { status: "ok"; model: string }
  | { status: "error"; message: string };

export default function ByokSettings() {
  const byok = useByok();
  const [providers, setProviders] = useState<ProviderInfo[]>([]);
  const [providersError, setProvidersError] = useState<string | null>(null);
  const [test, setTest] = useState<TestState>({ status: "idle" });

  useEffect(() => {
    fetchProviders()
      .then((res) => setProviders(res.providers))
      .catch(() =>
        setProvidersError("Could not reach the backend to load providers."),
      );
  }, []);

  const activeProvider = providers.find((p) => p.id === byok.provider);

  async function handleTest() {
    if (!byok.isConfigured || !activeProvider) return;
    setTest({ status: "testing" });
    try {
      const res = await testApiKey({
        provider: byok.provider,
        model: byok.model,
        api_key: byok.apiKey,
      });
      setTest({ status: "ok", model: res.model });
    } catch (e) {
      setTest({
        status: "error",
        message:
          e instanceof ApiError
            ? e.code === "invalid_key"
              ? "Key rejected by provider."
              : e.message
            : "Could not reach the backend.",
      });
    }
  }

  return (
    <div className="space-y-4">
      {/* Provider */}
      <div className="grid gap-4 sm:grid-cols-2">
        <label className="block">
          <span className="mb-1.5 block text-sm font-medium text-zinc-300">Provider</span>
          <select
            value={byok.provider}
            onChange={(e) => {
              const p = providers.find((x) => x.id === e.target.value);
              if (p) byok.setProvider(p.id, p.default_model);
            }}
            className="w-full rounded-xl border border-ink-700 bg-ink-850 px-3.5 py-2.5 text-sm text-zinc-200 focus:border-accent-500/60 focus:outline-none"
          >
            {providers.length === 0 && <option value={byok.provider}>{byok.provider}</option>}
            {providers.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </label>

        <label className="block">
          <span className="mb-1.5 block text-sm font-medium text-zinc-300">Model</span>
          <select
            value={byok.model}
            onChange={(e) => byok.setModel(e.target.value)}
            className="w-full rounded-xl border border-ink-700 bg-ink-850 px-3.5 py-2.5 text-sm text-zinc-200 focus:border-accent-500/60 focus:outline-none"
          >
            {(activeProvider?.models ?? []).map((m) => (
              <option key={m.id} value={m.id}>
                {m.label}
              </option>
            ))}
            {providers.length > 0 && !activeProvider && (
              <option value={byok.model}>{byok.model}</option>
            )}
          </select>
        </label>
      </div>

      {providersError && <p className="text-sm text-amber-300">{providersError}</p>}

      {/* API key */}
      <label className="block">
        <span className="mb-1.5 block text-sm font-medium text-zinc-300">
          API key {activeProvider ? `(${activeProvider.name})` : ""}
        </span>
        <input
          type="password"
          value={byok.apiKey}
          onChange={(e) => {
            byok.setApiKey(e.target.value);
            setTest({ status: "idle" });
          }}
          placeholder={
            byok.provider === "openai"
              ? "sk-…"
              : byok.provider === "anthropic"
                ? "sk-ant-…"
                : "AIza…"
          }
          autoComplete="off"
          spellCheck={false}
          className="w-full rounded-xl border border-ink-700 bg-ink-850 px-3.5 py-2.5 font-mono text-sm text-zinc-200 placeholder:text-zinc-600 focus:border-accent-500/60 focus:outline-none"
        />
      </label>

      <div className="flex flex-wrap items-center gap-3">
        <button
          onClick={handleTest}
          disabled={!byok.isConfigured || test.status === "testing"}
          className="rounded-lg bg-accent-600 px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-accent-500 disabled:cursor-not-allowed disabled:opacity-40"
        >
          {test.status === "testing" ? "Testing…" : "Test key"}
        </button>
        {byok.apiKey && (
          <button
            onClick={() => {
              byok.setApiKey("");
              setTest({ status: "idle" });
            }}
            className="text-sm text-zinc-500 transition-colors hover:text-zinc-300"
          >
            Clear key
          </button>
        )}
        <span
          className={`text-sm ${
            byok.isConfigured ? "text-emerald-300" : "text-zinc-500"
          }`}
        >
          {byok.isConfigured
            ? `Active: ${byok.provider} · ${byok.model}`
            : "No key configured"}
        </span>
      </div>

      {test.status === "ok" && (
        <p className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3.5 py-2.5 text-sm text-emerald-300">
          Key works — {test.model} responded successfully.
        </p>
      )}
      {test.status === "error" && (
        <p className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-sm text-rose-300">
          {test.message}
        </p>
      )}

      <p className="text-xs leading-relaxed text-zinc-600">
        Your key is held in memory only — it is never saved to the database, browser
        storage, or cookies, and is sent to the backend solely to authenticate AI
        requests.
      </p>
    </div>
  );
}
