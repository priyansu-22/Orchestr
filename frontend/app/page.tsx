import Link from "next/link";
import { Suspense } from "react";
import {
  ArrowRightIcon,
  ChatIcon,
  CheckIcon,
  ClockIcon,
  PlusIcon,
  TasksIcon,
} from "@/components/icons";
import { Avatar, Badge, Card, GhostLink, SectionHeader } from "@/components/ui";
import DashboardGreeting from "@/components/DashboardGreeting";
import DashboardSuggestions from "@/components/DashboardSuggestions";
import { activity, agenda, tasks, user } from "@/lib/data";

const kindTone: Record<string, "indigo" | "emerald" | "amber" | "zinc"> = {
  meeting: "indigo",
  task: "emerald",
  reminder: "amber",
  focus: "zinc",
};

export default function DashboardPage() {
  const activeTasks = tasks.filter((t) => t.status !== "done");
  const doneTasks = tasks.filter((t) => t.status === "done");
  const upcoming = agenda.filter((a) => a.kind !== "focus").length;

  const stats = [
    {
      label: "Active tasks",
      value: String(activeTasks.length),
      hint: `${activeTasks.filter((t) => t.priority === "high").length} high priority`,
      icon: TasksIcon,
      tone: "text-accent-300 bg-accent-500/10",
    },
    {
      label: "Upcoming commitments",
      value: String(upcoming),
      hint: "Today",
      icon: ClockIcon,
      tone: "text-emerald-300 bg-emerald-500/10",
    },
    {
      label: "Completed",
      value: String(doneTasks.length),
      hint: "All time",
      icon: CheckIcon,
      tone: "text-amber-300 bg-amber-500/10",
    },
  ];

  return (
    <div className="space-y-8">
      {/* Greeting */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <Suspense
            fallback={
              <div className="h-16 animate-pulse rounded-lg bg-ink-800/60" />
            }
          >
            <DashboardGreeting />
          </Suspense>
        </div>
        <div className="flex gap-2">
          <Link
            href="/chat"
            className="inline-flex items-center gap-2 rounded-lg bg-accent-600 px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-accent-500"
          >
            <ChatIcon className="h-4 w-4" />
            New conversation
          </Link>
          <Link
            href="/tasks"
            className="inline-flex items-center gap-2 rounded-lg border border-ink-600 bg-ink-900 px-4 py-2 text-sm font-medium text-zinc-200 transition-colors hover:bg-ink-800"
          >
            <PlusIcon className="h-4 w-4" />
            New task
          </Link>
        </div>
      </div>

      {/* Stats */}
      <div className="grid gap-4 sm:grid-cols-3">
        {stats.map(({ label, value, hint, icon: Icon, tone }) => (
          <Card key={label} className="p-5">
            <div className="flex items-center justify-between">
              <p className="text-sm text-zinc-400">{label}</p>
              <div className={`flex h-9 w-9 items-center justify-center rounded-lg ${tone}`}>
                <Icon className="h-4.5 w-4.5" />
              </div>
            </div>
            <p className="mt-3 text-3xl font-semibold tracking-tight text-zinc-50">{value}</p>
            <p className="mt-1 text-xs text-zinc-500">{hint}</p>
          </Card>
        ))}
      </div>

      {/* Proactive suggestions */}
      <DashboardSuggestions />

      {/* Agenda + Activity */}
      <div className="grid gap-6 lg:grid-cols-5">
        <Card className="p-5 lg:col-span-3">
          <SectionHeader
            title="Today's agenda"
            subtitle="What Orchestr has scheduled for you"
            action={<GhostLink href="/activity">View all</GhostLink>}
          />
          <ul className="divide-y divide-ink-700/60">
            {agenda.map((item) => (
              <li key={item.id} className="flex items-center gap-4 py-3 first:pt-0 last:pb-0">
                <div className="w-20 shrink-0 text-sm font-medium text-zinc-300 tabular-nums">
                  {item.time}
                  {item.endTime && <span className="text-zinc-600">–{item.endTime}</span>}
                </div>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium text-zinc-200">{item.title}</p>
                  {item.location && <p className="truncate text-xs text-zinc-500">{item.location}</p>}
                </div>
                <Badge tone={kindTone[item.kind]}>{item.kind}</Badge>
              </li>
            ))}
          </ul>
        </Card>

        <Card className="p-5 lg:col-span-2">
          <SectionHeader
            title="Recent activity"
            subtitle="What Orchestr has been doing"
            action={<GhostLink href="/activity">View all</GhostLink>}
          />
          <ul className="space-y-4">
            {activity.slice(0, 4).map((item) => (
              <li key={item.id} className="flex gap-3">
                <Avatar
                  initials={item.actor === "orchestr" ? "O" : user.initials}
                  className={`h-7 w-7 text-[10px] ${
                    item.actor === "orchestr" ? "bg-accent-600/20 text-accent-300 ring-accent-500/30" : ""
                  }`}
                />
                <div className="min-w-0">
                  <p className="text-sm leading-snug text-zinc-300">{item.text}</p>
                  <p className="mt-0.5 text-xs text-zinc-500">
                    {item.actor === "orchestr" ? "Orchestr" : user.name} · {item.timestamp}
                  </p>
                </div>
              </li>
            ))}
          </ul>
        </Card>
      </div>

      {/* Active tasks strip */}
      <Card className="p-5">
        <SectionHeader
          title="In motion"
          subtitle="Tasks Orchestr is currently tracking"
          action={<GhostLink href="/tasks">Open tasks</GhostLink>}
        />
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {activeTasks.slice(0, 3).map((task) => (
            <Link
              key={task.id}
              href="/tasks"
              className="group rounded-xl border border-ink-700/60 bg-ink-850 p-4 transition-colors hover:border-ink-600"
            >
              <div className="flex items-center justify-between gap-2">
                <Badge tone={task.priority === "high" ? "rose" : task.priority === "medium" ? "amber" : "zinc"}>
                  {task.priority}
                </Badge>
                {task.due && <span className="text-xs text-zinc-500">{task.due}</span>}
              </div>
              <p className="mt-2 text-sm font-medium text-zinc-200 group-hover:text-zinc-50">{task.title}</p>
              {task.detail && <p className="mt-1 line-clamp-2 text-xs text-zinc-500">{task.detail}</p>}
              <p className="mt-3 flex items-center gap-1 text-xs font-medium text-accent-300 opacity-0 transition-opacity group-hover:opacity-100">
                Open <ArrowRightIcon className="h-3.5 w-3.5" />
              </p>
            </Link>
          ))}
        </div>
      </Card>
    </div>
  );
}
