"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { PlusIcon, SendIcon, SparkleIcon, ToolIcon } from "@/components/icons";
import { Avatar } from "@/components/ui";
import { useByok } from "@/components/byok/ByokProvider";
import {
  ApiError,
  deriveToolActivity,
  getConversationMessages,
  listConversations,
  sendChatMessage,
  type ApiMessage,
  type ConversationSummary,
  type ToolActivity,
} from "@/lib/api";
import { user } from "@/lib/data";

interface DisplayMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  time: string;
  tools?: ToolActivity[];
}

function formatTime(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  return d.toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit", hour12: false });
}

function toDisplay(m: ApiMessage): DisplayMessage {
  const tools = deriveToolActivity(m.tool_events);
  return {
    id: m.id,
    role: m.role,
    content: m.content,
    time: formatTime(m.created_at),
    tools: tools.length ? tools : undefined,
  };
}

const toolStatusStyle: Record<ToolActivity["status"], string> = {
  success: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
  error: "border-rose-500/30 bg-rose-500/10 text-rose-300",
  confirmation_required: "border-amber-500/30 bg-amber-500/10 text-amber-300",
};

function humanize(name: string): string {
  return name.replace(/_/g, " ");
}

export default function ChatInterface() {
  const byok = useByok();
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<DisplayMessage[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [loadingHistory, setLoadingHistory] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);

  const refreshConversations = useCallback(async () => {
    try {
      const res = await listConversations();
      setConversations(res.conversations);
      return res.conversations;
    } catch {
      setConversations([]);
      return [];
    }
  }, []);

  const openConversation = useCallback(async (id: string) => {
    setActiveId(id);
    setLoadingHistory(true);
    setError(null);
    try {
      const res = await getConversationMessages(id);
      setMessages(res.messages.map(toDisplay));
    } catch (e) {
      setMessages([]);
      setError(e instanceof ApiError ? e.message : "Could not load conversation.");
    } finally {
      setLoadingHistory(false);
    }
  }, []);

  useEffect(() => {
    (async () => {
      const convs = await refreshConversations();
      if (convs.length > 0) {
        await openConversation(convs[0].id);
      } else {
        setLoadingHistory(false);
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, sending]);

  function newChat() {
    setActiveId(null);
    setMessages([]);
    setError(null);
  }

  async function send() {
    const text = input.trim();
    if (!text || sending) return;

    if (!byok.isConfigured) {
      setError("Add your provider and API key in Settings before chatting.");
      return;
    }

    const optimistic: DisplayMessage = {
      id: `local-${Date.now()}`,
      role: "user",
      content: text,
      time: new Date().toLocaleTimeString("en-US", {
        hour: "2-digit",
        minute: "2-digit",
        hour12: false,
      }),
    };
    setMessages((prev) => [...prev, optimistic]);
    setInput("");
    setSending(true);
    setError(null);

    try {
      const res = await sendChatMessage({
        message: text,
        provider: byok.provider,
        model: byok.model,
        api_key: byok.apiKey,
        conversation_id: activeId ?? undefined,
      });
      setActiveId(res.conversation_id);
      setMessages((prev) => [...prev, toDisplay(res.assistant_message)]);
      refreshConversations();
    } catch (e) {
      const msg =
        e instanceof ApiError
          ? e.code === "invalid_key"
            ? "API key rejected — check it in Settings."
            : e.message
          : "Something went wrong. Is the backend running?";
      setError(msg);
    } finally {
      setSending(false);
    }
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-2xl border border-ink-700/60 bg-ink-900">
      {/* Conversation bar */}
      <div className="flex items-center gap-2 border-b border-ink-700/60 px-4 py-2.5">
        <select
          value={activeId ?? ""}
          onChange={(e) => e.target.value && openConversation(e.target.value)}
          className="min-w-0 flex-1 truncate rounded-lg border border-ink-700 bg-ink-850 px-3 py-1.5 text-sm text-zinc-200 focus:border-accent-500/60 focus:outline-none"
          aria-label="Conversation"
        >
          <option value="">New conversation</option>
          {conversations.map((c) => (
            <option key={c.id} value={c.id}>
              {c.title}
            </option>
          ))}
        </select>
        <button
          onClick={newChat}
          className="flex shrink-0 items-center gap-1.5 rounded-lg border border-ink-700 px-3 py-1.5 text-sm font-medium text-zinc-300 transition-colors hover:bg-ink-800"
        >
          <PlusIcon className="h-4 w-4" />
          New
        </button>
      </div>

      {/* Messages */}
      <div className="min-h-0 flex-1 space-y-5 overflow-y-auto px-4 py-6 sm:px-6">
        {loadingHistory ? (
          <div className="flex h-full items-center justify-center text-sm text-zinc-500">
            Loading conversation…
          </div>
        ) : messages.length === 0 && !sending ? (
          <div className="flex h-full flex-col items-center justify-center gap-3 text-center">
            <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-accent-500/10 text-accent-300">
              <SparkleIcon className="h-5 w-5" />
            </div>
            <div>
              <p className="font-medium text-zinc-200">How can I help?</p>
              <p className="mt-1 max-w-sm text-sm text-zinc-500">
                {byok.isConfigured
                  ? `Chatting via ${byok.provider} · ${byok.model}.`
                  : "Configure your API key in Settings to start chatting."}
              </p>
            </div>
            {!byok.isConfigured && (
              <Link
                href="/settings"
                className="text-sm font-medium text-accent-300 hover:text-accent-400"
              >
                Open Settings →
              </Link>
            )}
          </div>
        ) : (
          messages.map((msg) => {
            const isUser = msg.role === "user";
            return (
              <div key={msg.id} className={`flex gap-3 ${isUser ? "flex-row-reverse" : ""}`}>
                {isUser ? (
                  <Avatar initials={user.initials} className="mt-1 h-8 w-8 text-[11px]" />
                ) : (
                  <div className="mt-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-accent-600/20 ring-1 ring-accent-500/30">
                    <SparkleIcon className="h-4 w-4 text-accent-300" />
                  </div>
                )}
                <div className={`max-w-[80%] sm:max-w-[70%] ${isUser ? "items-end" : "items-start"}`}>
                  <div
                    className={`rounded-2xl px-4 py-2.5 text-sm leading-relaxed whitespace-pre-wrap ${
                      isUser
                        ? "rounded-tr-md bg-accent-600 text-white"
                        : "rounded-tl-md border border-ink-700/70 bg-ink-850 text-zinc-200"
                    }`}
                  >
                    {msg.content}
                  </div>
                  <p className={`mt-1 px-1 text-[11px] text-zinc-600 ${isUser ? "text-right" : ""}`}>
                    {isUser ? user.name : "Orchestr"} · {msg.time}
                  </p>
                  {!isUser && msg.tools && msg.tools.length > 0 && (
                    <div className="mt-1.5 flex max-w-full flex-wrap gap-1.5 px-1">
                      {msg.tools.map((t, i) => (
                        <span
                          key={i}
                          title={t.summary}
                          className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-medium ${toolStatusStyle[t.status]}`}
                        >
                          <ToolIcon className="h-3 w-3" />
                          {humanize(t.name)}
                          <span className="opacity-70">
                            {t.status === "success"
                              ? "done"
                              : t.status === "confirmation_required"
                                ? "needs confirmation"
                                : "failed"}
                          </span>
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            );
          })
        )}
        {sending && (
          <div className="flex gap-3">
            <div className="mt-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-accent-600/20 ring-1 ring-accent-500/30">
              <SparkleIcon className="h-4 w-4 text-accent-300" />
            </div>
            <div className="flex items-center gap-1.5 rounded-2xl rounded-tl-md border border-ink-700/70 bg-ink-850 px-4 py-3">
              {[0, 1, 2].map((i) => (
                <span
                  key={i}
                  className="h-1.5 w-1.5 animate-bounce rounded-full bg-zinc-500"
                  style={{ animationDelay: `${i * 150}ms` }}
                />
              ))}
            </div>
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {/* Error banner */}
      {error && (
        <div className="mx-3 mb-2 flex items-center justify-between gap-3 rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-2.5 text-sm text-rose-300">
          <span>{error}</span>
          <button onClick={() => setError(null)} className="shrink-0 text-rose-300/70 hover:text-rose-200" aria-label="Dismiss">
            ✕
          </button>
        </div>
      )}

      {/* Input */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          send();
        }}
        className="flex items-center gap-2 border-t border-ink-700/60 p-3"
      >
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder={
            byok.isConfigured ? "Message Orchestr…" : "Configure your API key in Settings first…"
          }
          className="min-w-0 flex-1 rounded-xl border border-ink-700 bg-ink-850 px-4 py-2.5 text-sm text-zinc-200 placeholder:text-zinc-600 focus:border-accent-500/60 focus:outline-none"
        />
        <button
          type="submit"
          disabled={!input.trim() || sending}
          className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-accent-600 text-white transition-colors hover:bg-accent-500 disabled:cursor-not-allowed disabled:opacity-40"
          aria-label="Send message"
        >
          <SendIcon className="h-4.5 w-4.5" />
        </button>
      </form>
    </div>
  );
}
