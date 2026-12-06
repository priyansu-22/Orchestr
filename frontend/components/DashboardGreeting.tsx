"use client";

import { SparkleIcon } from "@/components/icons";
import { user } from "@/lib/data";

export default function DashboardGreeting() {
  const now = new Date();
  const hour = now.getHours();
  const greeting =
    hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";

  return (
    <>
      <p className="text-sm text-zinc-500">
        {now.toLocaleDateString("en-US", {
          weekday: "long",
          month: "long",
          day: "numeric",
        })}
      </p>
      <h1 className="mt-1 text-2xl font-semibold tracking-tight text-zinc-50 sm:text-3xl">
        {greeting}, {user.name}
      </h1>
      <p className="mt-2 flex items-center gap-1.5 text-sm text-zinc-400">
        <SparkleIcon className="h-4 w-4 text-accent-400" />
        Orchestr is monitoring 4 sources. Nothing needs your attention right now.
      </p>
    </>
  );
}
