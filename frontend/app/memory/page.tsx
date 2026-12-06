import type { Metadata } from "next";
import MemoryBrowser from "@/components/memory/MemoryBrowser";

export const metadata: Metadata = {
  title: "Memory — Orchestr",
};

export default function MemoryPage() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-zinc-50">Memory</h1>
        <p className="mt-1 text-sm text-zinc-500">
          What Orchestr has learned about you — extracted automatically from conversations.
        </p>
      </div>
      <MemoryBrowser />
    </div>
  );
}
