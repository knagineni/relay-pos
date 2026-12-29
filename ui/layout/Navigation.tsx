import {
  ShoppingBag,
  ReceiptText,
  Headphones,
  BookOpen,
  Activity,
  Radio,
  Sparkles,
} from "lucide-react";

const tabs = [
  ["Point of sale", ShoppingBag, "Build a sale"],
  ["Orders", ReceiptText, "Orders & approvals"],
  ["Support", Headphones, "Support desk"],
  ["Knowledge", BookOpen, "Policy library"],
  ["Activity", Activity, "Activity log"],
] as const;

export function Navigation({
  tab,
  issueCount,
  staff,
  onNavigate,
}: {
  tab: number;
  issueCount: number;
  staff: { name: string; role: string; restricted: boolean; auth?: string };
  onNavigate: (tab: number) => void;
}) {
  return (
    <header>
      <div className="nav">
        <div className="brand">
          <div>
            <Radio />
          </div>
          Relay
        </div>
        <nav>
          {tabs.map(([title, Icon], n) => (
            <button key={title} className={n === tab ? "chosen" : ""} onClick={() => onNavigate(n)}>
              <Icon size={17} />
              {title}
              {n === 2 && issueCount > 0 && <em>{issueCount}</em>}
            </button>
          ))}
        </nav>
        <div className="user">
          <i />
          {staff.restricted ? staff.name + " · " + staff.role : "Local demo"}
          {staff.auth === "oidc" && <a href="/auth/logout">Sign out</a>}
        </div>
      </div>
    </header>
  );
}

export function PageHeading({
  tab,
  openChat,
  storeId,
  canAssist,
}: {
  tab: number;
  openChat: () => void;
  storeId: string;
  canAssist: boolean;
}) {
  return (
    <div className="heading">
      <div>
        <small className="kicker">STORE {storeId} / WIRELESS RETAIL</small>
        <h1>{tabs[tab][2]}</h1>
      </div>
      <button className="ai" disabled={!canAssist} onClick={openChat}>
        <Sparkles size={17} /> Sales copilot
      </button>
    </div>
  );
}
