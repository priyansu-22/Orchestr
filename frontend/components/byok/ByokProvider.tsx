"use client";

import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useState,
  type ReactNode,
} from "react";

export interface ByokConfig {
  provider: string;
  model: string;
  /** Held in React state only — never persisted, never sent anywhere except /api requests. */
  apiKey: string;
}

interface ByokContextValue extends ByokConfig {
  isConfigured: boolean;
  setProvider: (provider: string, defaultModel: string) => void;
  setModel: (model: string) => void;
  setApiKey: (key: string) => void;
}

const ByokContext = createContext<ByokContextValue | null>(null);

export function ByokProvider({ children }: { children: ReactNode }) {
  const [config, setConfig] = useState<ByokConfig>({
    provider: "openai",
    model: "gpt-4o-mini",
    apiKey: "",
  });

  const setProvider = useCallback((provider: string, defaultModel: string) => {
    setConfig((c) => ({ ...c, provider, model: defaultModel }));
  }, []);

  const setModel = useCallback((model: string) => {
    setConfig((c) => ({ ...c, model }));
  }, []);

  const setApiKey = useCallback((apiKey: string) => {
    setConfig((c) => ({ ...c, apiKey }));
  }, []);

  const value = useMemo<ByokContextValue>(
    () => ({
      ...config,
      isConfigured: config.apiKey.trim().length >= 8,
      setProvider,
      setModel,
      setApiKey,
    }),
    [config, setProvider, setModel, setApiKey],
  );

  return <ByokContext.Provider value={value}>{children}</ByokContext.Provider>;
}

export function useByok(): ByokContextValue {
  const ctx = useContext(ByokContext);
  if (!ctx) throw new Error("useByok must be used within ByokProvider");
  return ctx;
}
