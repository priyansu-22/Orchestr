import type { Metadata } from "next";
import ActivityFeed from "@/components/activity/ActivityFeed";

export const metadata: Metadata = {
  title: "Activity — Orchestr",
};

export default function ActivityPage() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-zinc-50">Activity</h1>
        <p className="mt-1 text-sm text-zinc-500">
          Suggestions, reminders, and workflow updates from Orchestr.
        </p>
      </div>
      <ActivityFeed />
    </div>
  );
}
