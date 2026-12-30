// Describes FastAPI responses used by the workspace, including masked customers, quotes, orders and traces.

type Line = {
  id: string;
  device: string;
  monthly: number;
  plan: string;
  status: string;
  installment: number;
};
export type Customer = {
  masked?: boolean;
  name: string;
  id: string;
  region: string;
  locked: boolean;
  lines: Line[];
  version: number;
};
type Device = {
  name: string;
  storage: string;
  color: string;
  price: number;
  stock: number | null;
};
export type Item = {
  action: string;
  line: string;
  plan: string;
  sku: string;
  promo: boolean;
  trade: string;
};
export type Cart = { account: string; scenario: string; items: Item[] };

export type Quote = {
  rules: string;
  line_fee: number;
  months: number;
  revision: number;
  monthly: number;
  before: number;
  due: number;
  unchanged: number;
  after: number;
  rows: (Item & {
    offer: string | null;
    device: string;
    monthly: number;
    credit: number;
    installment: number;
    service: number;
  })[];
};
export type Audit = { kind: string; note: string; time: number; sale: string };
export type Sale = {
  actor: string;
  approved_by?: string;
  correlation?: string;
  step?: string;
  workflow?: string;
  executor?: string;
  provider?: Record<string, { status: string; ref: string }>;
  failure?: { step: string; reason: string };
  versions?: Quote[];
  run?: string;
  id: string;
  name: string;
  account: string;
  state: string;
  created: number;
  expires: number;
  quote: Quote;
  receipt: string | null;
  draft: { items: Item[]; scenario: string };
  events?: Audit[];
  affected?: string[];
};
export type Run = {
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
  proposal?: Item[];
  evidence?: { code: string; title: string; body: string }[];
  inventory?: { name: string; storage: string; color: string; stock: number }[] | null;
};
export type Data = {
  staff: { name: string; role: string; permissions: string[]; restricted: boolean; auth?: string };
  verifiedUntil?: number;
  storeId: string;
  ledger: string;
  executor: string;
  rules: { version: string; monthly: number };
  customers: Customer[];
  devices: Record<string, Device>;
  plans: Record<string, { gb: number; price: number }>;
  scenarios: Record<string, string>;
  actions: Record<string, string>;
  trades: Record<string, number>;
  sales: Sale[];
  events: Audit[];
  traces: Run[];
  engine: string;
  mode: string;
  offers: Record<string, string[]>;
};
