export type TaskStatus = "todo" | "in_progress" | "done";
export type TaskPriority = "low" | "medium" | "high";

export interface Task {
  id: string;
  title: string;
  detail?: string;
  status: TaskStatus;
  priority: TaskPriority;
  due?: string;
}

export interface AgendaItem {
  id: string;
  time: string;
  endTime?: string;
  title: string;
  kind: "meeting" | "task" | "reminder" | "focus";
  location?: string;
}

export interface ActivityItem {
  id: string;
  actor: "orchestr" | "user";
  text: string;
  timestamp: string;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  time: string;
}

export interface Plan {
  id: string;
  title: string;
  description: string;
  progress: number;
  steps: number;
  doneSteps: number;
  updatedAt: string;
}

export interface MemoryItem {
  id: string;
  category: string;
  content: string;
  updatedAt: string;
}

export const user = {
  name: "Alex",
  initials: "AR",
  role: "Personal Operator",
};

export const tasks: Task[] = [
  {
    id: "t1",
    title: "Prepare weekly review deck",
    detail: "Pull metrics from the last sprint and summarize blockers.",
    status: "in_progress",
    priority: "high",
    due: "Today, 5:00 PM",
  },
  {
    id: "t2",
    title: "Renew domain registration",
    detail: "orchestr.app expires in 12 days.",
    status: "todo",
    priority: "medium",
    due: "Dec 12",
  },
  {
    id: "t3",
    title: "Book flights for Lisbon trip",
    status: "todo",
    priority: "low",
    due: "Dec 8",
  },
  {
    id: "t4",
    title: "Reply to Dana about roadmap",
    status: "todo",
    priority: "medium",
  },
  {
    id: "t5",
    title: "Back up photo library",
    status: "done",
    priority: "low",
  },
  {
    id: "t6",
    title: "Fix CI flake in e2e suite",
    detail: "Retry logic times out on slow runners.",
    status: "done",
    priority: "high",
  },
];

export const agenda: AgendaItem[] = [
  { id: "a1", time: "09:00", endTime: "09:30", title: "Morning brief with Orchestr", kind: "focus" },
  { id: "a2", time: "10:30", endTime: "11:00", title: "Design sync — onboarding flow", kind: "meeting", location: "Studio / Zoom" },
  { id: "a3", time: "13:00", endTime: "14:00", title: "Deep work: weekly review deck", kind: "task" },
  { id: "a4", time: "16:30", endTime: "17:00", title: "Call with accountant", kind: "meeting", location: "Phone" },
];

export const activity: ActivityItem[] = [
  { id: "ac1", actor: "orchestr", text: "Rescheduled your dentist appointment to Thursday 10:00.", timestamp: "12 min ago" },
  { id: "ac2", actor: "user", text: "Asked Orchestr to summarize unread emails.", timestamp: "38 min ago" },
  { id: "ac3", actor: "orchestr", text: "Found 3 cheaper flights for Lisbon — saved options to Plans.", timestamp: "1 hr ago" },
  { id: "ac4", actor: "orchestr", text: "Completed task “Fix CI flake in e2e suite”.", timestamp: "3 hrs ago" },
  { id: "ac5", actor: "user", text: "Created plan “Launch checklist”.", timestamp: "Yesterday" },
  { id: "ac6", actor: "orchestr", text: "Learned your preferred meeting times: mornings before noon.", timestamp: "Yesterday" },
];

export const initialMessages: ChatMessage[] = [
  {
    id: "m1",
    role: "assistant",
    content:
      "Good morning, Alex. I reviewed your calendar — you have a design sync at 10:30 and a free block from 1–2 PM. What would you like to focus on?",
    time: "09:02",
  },
  {
    id: "m2",
    role: "user",
    content: "Can you draft a shortlist of questions for the design sync?",
    time: "09:04",
  },
  {
    id: "m3",
    role: "assistant",
    content:
      "Here's a draft:\n\n1. Which onboarding step has the highest drop-off?\n2. Should we gate the invite flow behind email verification?\n3. What does success look like for the first cohort?\n\nWant me to turn this into talking points or a doc?",
    time: "09:04",
  },
];

export const plans: Plan[] = [
  {
    id: "p1",
    title: "Launch checklist",
    description: "Everything needed before the public beta opens.",
    progress: 68,
    steps: 19,
    doneSteps: 13,
    updatedAt: "2 hrs ago",
  },
  {
    id: "p2",
    title: "Lisbon trip",
    description: "Flights, stay, and a loose itinerary for the long weekend.",
    progress: 35,
    steps: 12,
    doneSteps: 4,
    updatedAt: "Yesterday",
  },
  {
    id: "p3",
    title: "Quarterly taxes",
    description: "Gather documents, categorize expenses, file extension if needed.",
    progress: 15,
    steps: 8,
    doneSteps: 1,
    updatedAt: "3 days ago",
  },
];

export const memories: MemoryItem[] = [
  { id: "mem1", category: "Preferences", content: "Prefers morning meetings before noon; afternoons are for deep work.", updatedAt: "Yesterday" },
  { id: "mem2", category: "Preferences", content: "Uses dark mode everywhere; dislikes cluttered dashboards.", updatedAt: "Last week" },
  { id: "mem3", category: "People", content: "Dana is the engineering lead — prefers async updates over meetings.", updatedAt: "Last week" },
  { id: "mem4", category: "Projects", content: "Orchestr beta targets solo founders and small teams.", updatedAt: "2 weeks ago" },
  { id: "mem5", category: "Facts", content: "Allergic to shellfish; favorite restaurant is Osteria Kiko.", updatedAt: "3 weeks ago" },
  { id: "mem6", category: "Habits", content: "Reviews finances every Sunday evening.", updatedAt: "3 weeks ago" },
];
