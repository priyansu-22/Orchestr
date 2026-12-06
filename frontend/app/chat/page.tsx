import type { Metadata } from "next";
import ChatInterface from "@/components/chat/ChatInterface";

export const metadata: Metadata = {
  title: "Chat — Orchestr",
};

export default function ChatPage() {
  return (
    <div className="flex h-[calc(100vh-7rem)] flex-col lg:h-[calc(100vh-3.5rem)]">
      <div className="mb-4">
        <h1 className="text-2xl font-semibold tracking-tight text-zinc-50">Chat</h1>
        <p className="mt-1 text-sm text-zinc-500">
          Talk to Orchestr — powered by your own API key.
        </p>
      </div>
      <ChatInterface />
    </div>
  );
}
