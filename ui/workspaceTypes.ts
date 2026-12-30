// Describes FastAPI responses used by the workspace, including masked customers, quotes, orders and traces.

type ServiceLine = {
  id: string;
  device: string;
  monthly: number;
  plan: string;
  status: string;
};
export type WirelessAccount = {
  masked?: boolean;
  name: string;
  id: string;
  region: string;
  locked: boolean;
  lines: ServiceLine[];
  version: number;
};
type Equipment = {
  name: string;
  storage: string;
  color: string;
  installment: number;
  stock: number | null;
};
export type LineChange = {
  action: string;
  line: string;
  plan: string;
  sku: string;
  promo: boolean;
  trade: string;
};
export type CartDraft = { account: string; scenario: string; items: LineChange[] };

export type QuoteRevision = {
  rules: string;
  line_fee: number;
  months: number;
  revision: number;
  monthly: number;
  before: number;
  due: number;
  unchanged: number;
  after: number;
  rows: (Pick<LineChange, "action" | "line" | "plan"> & {
    offer: string | null;
    device: string;
    monthly: number;
    credit: number;
    installment: number;
    service: number;
  })[];
};
export type AuditEvent = { kind: string; note: string; time: number; sale: string };
export type WirelessOrder = {
  actor: string;
  approved_by?: string;
  correlation?: string;
  step?: string;
  workflow?: string;
  executor?: string;
  provider?: Record<string, { status: string; ref: string }>;
  failure?: { reason: string };
  versions?: QuoteRevision[];
  run?: string;
  id: string;
  name: string;
  account: string;
  state: string;
  created: number;
  expires: number;
  quote: QuoteRevision;
  receipt: string | null;
  draft: Pick<CartDraft, "scenario">;
  events?: AuditEvent[];
  affected?: string[];
};
export type CopilotRun = {
  id: string;
  account: string;
  question: string;
  reply: string;
  engine: string;
  time: number;
  planner: string;
  intent: string;
  status?: "completed" | "clarification" | "failed" | "timed_out" | "cancelled";
  duration_ms?: number;
  tool_attempts?: number;
  trace: { node: string; detail: string; ms: number }[];
  proposal?: LineChange[];
  evidence?: { code: string; title: string; body: string }[];
  inventory?: { name: string; storage: string; color: string; stock: number }[] | null;
};
export type WorkspaceSnapshot = {
  staff: { name: string; role: string; permissions: string[]; restricted: boolean; auth?: string };
  verifiedUntil?: number;
  storeId: string;
  ledger: string;
  executor: string;
  rules: { monthly: number; months: number };
  customers: WirelessAccount[];
  devices: Record<string, Equipment>;
  plans: Record<string, { name: string; gb: number; price: number }>;
  scenarios: Record<string, string>;
  actions: Record<string, string>;
  trades: Record<string, number>;
  sales: WirelessOrder[];
  events: AuditEvent[];
  traces: CopilotRun[];
  engine: string;
  mode: string;
  offers: Record<string, string[]>;
};
