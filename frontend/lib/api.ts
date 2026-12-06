const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
const SESSION_STORAGE_KEY = "orchestr.session_id";

export function getSessionId(): string {
  if (typeof window === "undefined") return "";
  let id = window.localStorage.getItem(SESSION_STORAGE_KEY);
  if (!id) {
    id = window.crypto.randomUUID();
    window.localStorage.setItem(SESSION_STORAGE_KEY, id);
  }
  return id;
}

export class ApiError extends Error {
  status: number;
  code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      "X-Session-Id": getSessionId(),
      ...(init?.headers ?? {}),
    },
  });

  if (!res.ok) {
    let code = "request_failed";
    let message = `Request failed (HTTP ${res.status}).`;
    try {
      const body = await res.json();
      const detail = body?.detail;
      if (typeof detail === "string") {
        message = detail;
      } else if (detail && typeof detail === "object") {
        code = detail.code ?? code;
        message = detail.message ?? message;
      }
    } catch {
      // non-JSON error body — keep defaults
    }
    throw new ApiError(res.status, code, message);
  }
  return res.json() as Promise<T>;
}

// --- Types ---------------------------------------------------------------

export interface ProviderModel {
  id: string;
  label: string;
}

export interface ProviderInfo {
  id: string;
  name: string;
  default_model: string;
  models: ProviderModel[];
}

export interface ConversationSummary {
  id: string;
  title: string;
  created_at: string | null;
  updated_at: string | null;
}

export interface TranscriptEvent {
  type: "msg" | "tool_calls" | "tool_result";
  role?: string;
  content?: string;
  text?: string | null;
  calls?: { id: string; name: string; arguments: Record<string, unknown> }[];
  call_id?: string;
  name?: string;
  ok?: boolean;
  result?: Record<string, unknown>;
}

export interface ApiMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  tool_events?: TranscriptEvent[] | null;
  created_at: string | null;
}

export interface ToolActivity {
  name: string;
  status: "success" | "error" | "confirmation_required";
  summary: string;
}

export interface ChatResponse {
  conversation_id: string;
  conversation_title: string;
  user_message: ApiMessage;
  assistant_message: ApiMessage;
  tool_events: ToolActivity[];
}

/** Derive user-facing tool activity from stored transcript events. */
export function deriveToolActivity(events?: TranscriptEvent[] | null): ToolActivity[] {
  if (!events?.length) return [];
  const byCallId = new Map<string, ToolActivity>();
  const order: string[] = [];
  for (const e of events) {
    if (e.type === "tool_calls" && e.calls) {
      for (const c of e.calls) {
        byCallId.set(c.id, { name: c.name, status: "error", summary: c.name });
        order.push(c.id);
      }
    } else if (e.type === "tool_result" && e.call_id) {
      const entry = byCallId.get(e.call_id);
      if (entry) {
        const result = e.result ?? {};
        entry.status = e.ok
          ? "success"
          : result.requires_confirmation
            ? "confirmation_required"
            : "error";
        entry.summary = String(
          result.summary ?? result.message ?? entry.name,
        ).slice(0, 160);
      }
    }
  }
  return order.map((id) => byCallId.get(id)!).filter(Boolean);
}

// --- Endpoints ------------------------------------------------------------

export function fetchProviders(): Promise<{ providers: ProviderInfo[] }> {
  return apiFetch("/api/providers");
}

export function testApiKey(body: {
  provider: string;
  model?: string;
  api_key: string;
}): Promise<{ ok: boolean; provider: string; model: string }> {
  return apiFetch("/api/chat/test", { method: "POST", body: JSON.stringify(body) });
}

export function sendChatMessage(body: {
  message: string;
  provider: string;
  model: string;
  api_key: string;
  conversation_id?: string;
}): Promise<ChatResponse> {
  return apiFetch("/api/chat", { method: "POST", body: JSON.stringify(body) });
}

export function listConversations(): Promise<{ conversations: ConversationSummary[] }> {
  return apiFetch("/api/conversations");
}

export function getConversationMessages(
  conversationId: string,
): Promise<{ conversation: ConversationSummary; messages: ApiMessage[] }> {
  return apiFetch(`/api/conversations/${conversationId}/messages`);
}

// --- Memories ---------------------------------------------------------------

export type MemoryCategory = "profile" | "episodic" | "semantic" | "procedural";
export type MemoryStatus = "active" | "superseded" | "all";

export interface Memory {
  id: string;
  category: MemoryCategory | string;
  content: string;
  importance: number;
  confidence: number;
  source: "explicit" | "inferred" | string;
  status: "active" | "superseded" | string;
  source_conversation_id: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export function listMemories(params?: {
  category?: string;
  q?: string;
  status?: MemoryStatus;
  limit?: number;
}): Promise<{ memories: Memory[] }> {
  const sp = new URLSearchParams();
  if (params?.category) sp.set("category", params.category);
  if (params?.q) sp.set("q", params.q);
  if (params?.status) sp.set("status", params.status);
  if (params?.limit) sp.set("limit", String(params.limit));
  const qs = sp.toString();
  return apiFetch(`/api/memories${qs ? `?${qs}` : ""}`);
}

export function updateMemory(
  id: string,
  body: Partial<Pick<Memory, "content" | "importance" | "confidence" | "status">>,
): Promise<Memory> {
  return apiFetch(`/api/memories/${id}`, { method: "PATCH", body: JSON.stringify(body) });
}

export function deleteMemory(id: string): Promise<void> {
  return apiFetch(`/api/memories/${id}`, { method: "DELETE" });
}

export interface SessionPrefs {
  auto_memory: boolean;
  proactive_enabled: boolean;
  notifications_enabled: boolean;
}

export function getPrefs(): Promise<SessionPrefs> {
  return apiFetch("/api/settings");
}

export function putPrefs(body: Partial<SessionPrefs>): Promise<SessionPrefs> {
  return apiFetch("/api/settings", { method: "PUT", body: JSON.stringify(body) });
}

// --- Tasks -------------------------------------------------------------------

export interface BackendTask {
  id: string;
  title: string;
  status: "todo" | "in_progress" | "done" | string;
  created_at: string | null;
  updated_at: string | null;
}

export function listBackendTasks(status?: string): Promise<{ tasks: BackendTask[] }> {
  const qs = status ? `?status=${status}` : "";
  return apiFetch(`/api/tasks${qs}`);
}

export function createBackendTask(title: string): Promise<BackendTask> {
  return apiFetch("/api/tasks", { method: "POST", body: JSON.stringify({ title }) });
}

export function updateBackendTask(
  id: string,
  body: Partial<Pick<BackendTask, "title" | "status">>,
): Promise<BackendTask> {
  return apiFetch(`/api/tasks/${id}`, { method: "PATCH", body: JSON.stringify(body) });
}

export function deleteBackendTask(id: string): Promise<void> {
  return apiFetch(`/api/tasks/${id}`, { method: "DELETE" });
}

// --- Plans -------------------------------------------------------------------

export interface PlanStep {
  id: string;
  plan_id: string;
  description: string;
  status: "pending" | "running" | "completed" | "failed" | "skipped" | string;
  step_order: number;
  depends_on: number[] | null;
  tool_name: string | null;
  result: string | null;
  error: string | null;
  attempts: number;
  created_at: string | null;
  updated_at: string | null;
  started_at: string | null;
  completed_at: string | null;
}

export interface PlanSummary {
  id: string;
  title: string;
  description: string;
  status: string;
  deadline: string | null;
  steps_total: number;
  steps_completed: number;
  steps_failed: number;
  running: boolean;
  created_at: string | null;
  updated_at: string | null;
}

export interface PlanDetail extends PlanSummary {
  steps: PlanStep[];
  pending_approvals?: ApprovalRequest[];
}

export interface ApprovalRequest {
  id: string;
  plan_id: string;
  step_id: string | null;
  tool_name: string;
  arguments: Record<string, unknown> | null;
  status: "pending" | "approved" | "rejected" | string;
  created_at: string | null;
  resolved_at: string | null;
}

export interface ByokFields {
  provider: string;
  model: string;
  api_key: string;
}

// --- Notifications / suggestions / schedules (Phase 7) ------------------------

export interface AppNotification {
  id: string;
  type: "suggestion" | "info" | "alert" | string;
  title: string;
  body: string;
  ref_id: string | null;
  status: "unread" | "read" | "dismissed" | "accepted" | "rejected" | string;
  created_at: string | null;
}

export function listNotifications(unreadOnly = false): Promise<{ notifications: AppNotification[] }> {
  return apiFetch(`/api/notifications${unreadOnly ? "?unread=true" : ""}`);
}

export function markNotificationRead(id: string): Promise<AppNotification> {
  return apiFetch(`/api/notifications/${id}/read`, { method: "POST" });
}

export function dismissNotification(id: string): Promise<AppNotification> {
  return apiFetch(`/api/notifications/${id}/dismiss`, { method: "POST" });
}

export function markAllNotificationsRead(): Promise<{ marked: number }> {
  return apiFetch("/api/notifications/read-all", { method: "POST" });
}

export function listSuggestions(): Promise<{ suggestions: AppNotification[] }> {
  return apiFetch("/api/suggestions");
}

export function acceptSuggestion(id: string): Promise<AppNotification> {
  return apiFetch(`/api/suggestions/${id}/accept`, { method: "POST" });
}

export function dismissSuggestion(id: string): Promise<AppNotification> {
  return apiFetch(`/api/suggestions/${id}/dismiss`, { method: "POST" });
}

export interface ScheduledJob {
  id: string;
  name: string;
  kind: "reminder" | "proactive_check" | "plan_review" | string;
  payload: Record<string, unknown> | null;
  run_at: string | null;
  recurrence: string | null;
  interval_minutes: number | null;
  next_run_at: string | null;
  last_run_at: string | null;
  last_result: string | null;
  status: "active" | "paused" | "done" | "failed" | string;
  created_at: string | null;
}

export function listSchedules(): Promise<{ schedules: ScheduledJob[] }> {
  return apiFetch("/api/schedules");
}

export function createSchedule(body: {
  name: string;
  kind: string;
  run_at?: string;
  recurrence?: string;
  interval_minutes?: number;
  payload?: Record<string, unknown>;
}): Promise<ScheduledJob> {
  return apiFetch("/api/schedules", { method: "POST", body: JSON.stringify(body) });
}

export function updateSchedule(
  id: string,
  body: Partial<Pick<ScheduledJob, "name" | "run_at" | "recurrence" | "status">>,
): Promise<ScheduledJob> {
  return apiFetch(`/api/schedules/${id}`, { method: "PATCH", body: JSON.stringify(body) });
}

export function deleteSchedule(id: string): Promise<void> {
  return apiFetch(`/api/schedules/${id}`, { method: "DELETE" });
}

export function createPlan(goal: string, byok: ByokFields): Promise<PlanDetail> {
  return apiFetch("/api/plans", { method: "POST", body: JSON.stringify({ goal, ...byok }) });
}

export function listPlans(): Promise<{ plans: PlanSummary[] }> {
  return apiFetch("/api/plans");
}

export function getPlan(id: string): Promise<PlanDetail> {
  return apiFetch(`/api/plans/${id}`);
}

export function updatePlan(
  id: string,
  body: Partial<Pick<PlanSummary, "title" | "description" | "deadline">>,
): Promise<PlanDetail> {
  return apiFetch(`/api/plans/${id}`, { method: "PATCH", body: JSON.stringify(body) });
}

export function cancelPlan(id: string): Promise<PlanDetail> {
  return apiFetch(`/api/plans/${id}/cancel`, { method: "POST" });
}

export function startPlan(id: string, byok: ByokFields): Promise<PlanSummary> {
  return apiFetch(`/api/plans/${id}/start`, { method: "POST", body: JSON.stringify(byok) });
}

export function pausePlan(id: string): Promise<PlanSummary> {
  return apiFetch(`/api/plans/${id}/pause`, { method: "POST" });
}

export function resumePlan(id: string, byok: ByokFields): Promise<PlanSummary> {
  return apiFetch(`/api/plans/${id}/resume`, { method: "POST", body: JSON.stringify(byok) });
}

export function retryPlan(id: string, byok: ByokFields): Promise<PlanDetail> {
  return apiFetch(`/api/plans/${id}/retry`, { method: "POST", body: JSON.stringify(byok) });
}

export function approveRequest(id: string, byok: ByokFields): Promise<ApprovalRequest> {
  return apiFetch(`/api/approvals/${id}/approve`, { method: "POST", body: JSON.stringify(byok) });
}

export function rejectRequest(id: string, byok: ByokFields): Promise<ApprovalRequest> {
  return apiFetch(`/api/approvals/${id}/reject`, { method: "POST", body: JSON.stringify(byok) });
}

export function getPlanHistory(id: string): Promise<{
  plan: PlanDetail;
  approvals: ApprovalRequest[];
  tool_calls: {
    id: string;
    tool_name: string;
    arguments: Record<string, unknown> | null;
    status: string;
    result: string | null;
    created_at: string | null;
  }[];
}> {
  return apiFetch(`/api/plans/${id}/history`);
}
