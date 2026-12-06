import type { Metadata } from "next";
import { Avatar, Card, SectionHeader } from "@/components/ui";
import SettingsToggles from "@/components/settings/SettingsToggles";
import ByokSettings from "@/components/settings/ByokSettings";
import AutoMemoryToggle from "@/components/settings/AutoMemoryToggle";
import ProactiveSettings from "@/components/settings/ProactiveSettings";
import ScheduleManager from "@/components/settings/ScheduleManager";
import { user } from "@/lib/data";

export const metadata: Metadata = {
  title: "Settings — Orchestr",
};

const integrations = [
  { name: "Email", description: "Gmail or Outlook — read, summarize, draft replies." },
  { name: "Calendar", description: "Google Calendar or Outlook — schedule and reschedule." },
  { name: "Files", description: "Local folders and cloud drives Orchestr can search." },
  { name: "Messaging", description: "Reach you on Slack, Telegram, or SMS." },
];

export default function SettingsPage() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-zinc-50">Settings</h1>
        <p className="mt-1 text-sm text-zinc-500">Profile, preferences, and connections.</p>
      </div>

      <Card className="flex items-center gap-4 p-5">
        <Avatar initials={user.initials} className="h-14 w-14 text-lg" />
        <div>
          <p className="text-lg font-semibold text-zinc-100">{user.name}</p>
          <p className="text-sm text-zinc-500">{user.role} · alex@example.com</p>
        </div>
      </Card>

      <Card className="p-5">
        <SectionHeader
          title="AI provider (BYOK)"
          subtitle="Bring your own API key — it stays in memory only"
        />
        <ByokSettings />
      </Card>

      <Card className="p-5">
        <SectionHeader title="Memory" subtitle="What Orchestr is allowed to remember" />
        <AutoMemoryToggle />
      </Card>

      <Card className="p-5">
        <SectionHeader
          title="Proactive intelligence"
          subtitle="Suggestions and notifications Orchestr can surface"
        />
        <ProactiveSettings />
      </Card>

      <ScheduleManager />

      <Card className="p-5">
        <SectionHeader title="Preferences" subtitle="How Orchestr should behave" />
        <SettingsToggles />
      </Card>

      <Card className="p-5">
        <SectionHeader
          title="Integrations"
          subtitle="Connect the services Orchestr can act on"
        />
        <ul className="grid gap-3 sm:grid-cols-2">
          {integrations.map((item) => (
            <li
              key={item.name}
              className="flex items-center justify-between gap-3 rounded-xl border border-ink-700/60 bg-ink-850 p-4"
            >
              <div>
                <p className="text-sm font-medium text-zinc-200">{item.name}</p>
                <p className="mt-0.5 text-xs text-zinc-500">{item.description}</p>
              </div>
              <span className="shrink-0 rounded-full bg-ink-700/60 px-2.5 py-1 text-xs font-medium text-zinc-400">
                Coming soon
              </span>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}
