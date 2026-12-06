import type { Metadata } from "next";
import TaskBoard from "@/components/tasks/TaskBoard";

export const metadata: Metadata = {
  title: "Tasks — Orchestr",
};

export default function TasksPage() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-zinc-50">Tasks</h1>
        <p className="mt-1 text-sm text-zinc-500">
          Tasks Orchestr tracks for you — synced with your chat and plans.
        </p>
      </div>
      <TaskBoard />
    </div>
  );
}
