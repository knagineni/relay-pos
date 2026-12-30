// Defines the workspace tabs and renders staff identity and page headings.

import {
  ShoppingBag,
  ReceiptText,
  Headphones,
  BookOpen,
  Activity,
  Radio,
  Sparkles,
} from "lucide-react";

const tabs = {
  sale: { title: "Point of sale", Icon: ShoppingBag, heading: "Wireless sales" },
  orders: { title: "Orders", Icon: ReceiptText, heading: "Order review" },
  support: { title: "Support", Icon: Headphones, heading: "Transaction support" },
  knowledge: { title: "Knowledge", Icon: BookOpen, heading: "Policy library" },
  activity: { title: "Activity", Icon: Activity, heading: "Activity log" },
};

export type WorkspaceTab = keyof typeof tabs;
const tabOrder: WorkspaceTab[] = ["sale", "orders", "support", "knowledge", "activity"];

export function WorkspaceNavigation({
  tab,
  issueCount,
  staff,
  onNavigate,
}: {
  tab: WorkspaceTab;
  issueCount: number;
  staff: { name: string; role: string; restricted: boolean; auth?: string };
  onNavigate: (tab: WorkspaceTab) => void;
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
          {tabOrder.map((page) => {
            const { title, Icon } = tabs[page];
            return (
              <button
                key={page}
                className={page === tab ? "chosen" : ""}
                onClick={() => onNavigate(page)}
              >
                <Icon size={17} />
                {title}
                {page === "support" && issueCount > 0 && <em>{issueCount}</em>}
              </button>
            );
          })}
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
  tab: WorkspaceTab;
  openChat: () => void;
  storeId: string;
  canAssist: boolean;
}) {
  return (
    <div className="heading">
      <div>
        <small className="kicker">STORE {storeId} / WIRELESS RETAIL</small>
        <h1>{tabs[tab].heading}</h1>
      </div>
      <button className="ai" disabled={!canAssist} onClick={openChat}>
        <Sparkles size={17} /> Sales copilot
      </button>
    </div>
  );
}
