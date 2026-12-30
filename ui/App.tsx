// Owns the workspace state and coordinates customer selection, cart editing, checkout and Copilot.

import { X, Check, TriangleAlert, Radio } from "lucide-react";
import { WorkspaceDrawer, type WorkspacePanel } from "./layout/WorkspaceDrawer";
import { WorkspaceNavigation, PageHeading, type WorkspaceTab } from "./layout/WorkspaceNavigation";
import type { WorkspaceSnapshot, WirelessAccount, LineChange, WirelessOrder } from "./workspaceTypes";
import { useCallback, useEffect, useState } from "react";
import { pendingOrderStates } from "./orders/OrderStatus";
import { AccountVerification } from "./accounts/AccountVerification";
import { workspaceRequest, setVerification } from "./workspaceApi";
import { LineConfiguration } from "./quotes/LineConfiguration";
import { OrderEstimate } from "./quotes/OrderEstimate";
import { AccountProfile } from "./accounts/AccountProfile";
import { AccountSearch } from "./accounts/AccountSearch";
import { NewAccount } from "./accounts/NewAccount";
import { OrderDetails } from "./orders/OrderDetails";
import { OrderSearch } from "./orders/OrderSearch";
import { OrderSupport } from "./orders/OrderSupport";
import { ActivityLog } from "./activity/ActivityLog";
import { SalesCopilot } from "./copilot/SalesCopilot";

import { useCartDraft } from "./quotes/useCartDraft";
import { useOrderCheckout } from "./orders/useOrderCheckout";
import { useSalesCopilot } from "./copilot/useSalesCopilot";

const DEFAULT_ACCOUNT = "AC-1001";

export function App() {
  const [data, setData] = useState<WorkspaceSnapshot | null>(null);
  const [customerId, setCustomerId] = useState(DEFAULT_ACCOUNT);
  const [pendingAccount, setPendingAccount] = useState("");
  const [tab, setTab] = useState<WorkspaceTab>("sale");
  const [overlay, setOverlay] = useState<WorkspacePanel | "">("");
  const [filter, setFilter] = useState("");
  const [accountName, setName] = useState("");
  const [region, setRegion] = useState("WEST");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [errorMessage, setErrorMessage] = useState("");
  const [showRuns, setShowRuns] = useState(true);
  const [onlyPending, setOnlyPending] = useState(false);

  const loadStore = useCallback(async (account: string) => {
    const path =
      account === DEFAULT_ACCOUNT
        ? "store"
        : "store?account=" + encodeURIComponent(account);
    const snapshot = await workspaceRequest<WorkspaceSnapshot>(path);
    setData(snapshot);
    return snapshot;
  }, []);
  const reload = useCallback(
    () => loadStore(customerId),
    [loadStore, customerId],
  );
  useEffect(() => {
    loadStore(DEFAULT_ACCOUNT).catch((error) => setErrorMessage(error.message));
  }, [loadStore]);

  const customer = data?.customers.find(
    (candidate) => candidate.id === customerId,
  );
  const canSell = data?.staff.permissions.includes("sell") ?? false;
  const copilotEnabled =
    !!data?.staff.permissions.includes("assist") && data.engine !== "Disabled";
  const canAssist = copilotEnabled && !customer?.masked;
  const runs = data?.traces.filter((run) => run.account === customerId) ?? [];
  const cart = useCartDraft(customerId, customer, canSell, data?.sales.length);
  const checkout = useOrderCheckout({
    orderOpen: overlay === "order",
    showOrder: () => setOverlay("order"),
    refreshStore: reload,
    reportError: setErrorMessage,
  });
  const { sale, agree } = checkout;
  const copilot = useSalesCopilot(copilotEnabled, customerId, runs);

  const close = useCallback(() => {
    setOverlay("");
    setErrorMessage("");
    agree(false);
    setFilter("");
  }, [agree]);

  useEffect(() => {
    function closeOnEscape(event: KeyboardEvent) {
      if (event.key === "Escape" && !busy) close();
    }
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [busy, close]);

  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(""), 4500);
    return () => clearTimeout(timer);
  }, [notice]);

  useEffect(() => {
    if (!data?.verifiedUntil) return;
    const timer = setTimeout(
      () => location.reload(),
      Math.max(0, data.verifiedUntil * 1000 - Date.now()),
    );
    return () => clearTimeout(timer);
  }, [data?.verifiedUntil]);

  async function act(operation: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setErrorMessage("");
    try {
      await operation();
    } catch (error) {
      setErrorMessage((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (!data || !customer) {
    return (
      <div className="loader">
        <Radio /> {errorMessage || "Loading store…"}{" "}
        {errorMessage && <button onClick={() => location.reload()}>Retry</button>}
      </div>
    );
  }

  const { customers, staff } = data;
  const issues = data.sales.filter((order) => pendingOrderStates.includes(order.state));

  function pick(nextCustomer: WirelessAccount) {
    setCustomerId(nextCustomer.id);
    cart.reset(nextCustomer);
    checkout.clear();
    copilot.clear();
    setTab("sale");
    close();
  }

  function selectLine(line: string) {
    cart.selectLine(line);
    copilot.selectLine(line);
  }

  function decide(decision: "approve" | "decline" | "recover") {
    return act(async () => {
      const result = await checkout.decide(decision);
      if (!result) return;
      if (result.state === "AWAITING_APPROVAL") {
        setNotice("The price changed. Review the revised quote.");
        return;
      }
      setTab("orders");
      cart.completeCheckout();
      setOnlyPending(false);
      setFilter("");
    });
  }

  function openChat() {
    copilot.setDiagnosis("");
    setOverlay("copilot");
    setErrorMessage("");
  }

  async function ask(text: string, target?: WirelessOrder) {
    if (copilot.thinking || !text.trim()) return;
    setErrorMessage("");
    setOverlay("copilot");
    if (target && target.account !== customerId) {
      setCustomerId(target.account);
      const targetCustomer = customers.find(
        (candidate) => candidate.id === target.account,
      );
      if (targetCustomer) cart.reset(targetCustomer, true);
    }
    try {
      await copilot.ask(text, target, loadStore);
    } catch (error) {
      setErrorMessage((error as Error).message);
    }
  }

  const onOpen = (id: string) => act(() => checkout.open(id));

  function verifyCustomer(code: string) {
    const supportStaff = staff.role === "support";
    return act(async () => {
      // Verification consumes the code even if refreshing the store fails.
      if (pendingAccount !== customerId) {
        const result = await workspaceRequest<{ verification: string }>("verify", {
          account: customerId,
          code,
        });
        setVerification(result.verification);
        setPendingAccount(customerId);
      }
      const snapshot = await reload();
      setPendingAccount("");
      const verified = snapshot.customers.find(
        (candidate) => candidate.id === customerId,
      );
      if (!verified || verified.masked)
        throw new Error("Request a fresh demo code and try again.");
      pick(verified);
      if (!canSell) setTab(supportStaff ? "support" : "orders");
    });
  }

  function onCreate() {
    return act(async () => {
      const created = await workspaceRequest<WirelessAccount>("customers", {
        name: accountName,
        region,
      });
      await reload();
      pick(created);
      setName("");
    });
  }

  function loadProposal(rows: LineChange[], run: string) {
    cart.loadProposal(rows, run);
    if (rows[0].line) copilot.selectLine(rows[0].line);
    setTab("sale");
    close();
  }

  return (
    <>
      <WorkspaceNavigation
        staff={data.staff}
        tab={tab}
        issueCount={issues.length}
        onNavigate={(page) => {
          setTab(page);
          close();
          setOnlyPending(false);
        }}
      />
      <main>
        <PageHeading
          tab={tab}
          openChat={openChat}
          storeId={data.storeId}
          canAssist={canAssist}
        />
        {tab === "sale" && (
          <>
            <AccountProfile
              customer={customer}
              setOverlay={setOverlay}
              canSell={canSell}
            />
            {customer.masked ? (
              <AccountVerification
                key={customer.id}
                account={customer.id}
                busy={busy}
                codeAccepted={pendingAccount === customer.id}
                onVerify={verifyCustomer}
              />
            ) : !canSell ? (
              <p>
                Account verified. Open Orders or Support to investigate
                transactions.
              </p>
            ) : (
              <div className="workspace">
                <LineConfiguration
                  customer={customer}
                  catalog={data}
                  active={cart.active}
                  action={cart.changeAction}
                  update={cart.update}
                  setLine={selectLine}
                />
                <OrderEstimate
                  extra={cart.extra}
                  quote={cart.quote}
                  reason={cart.estimateError}
                  busy={busy}
                  save={() => act(() => checkout.save(cart.submission()))}
                  onRemove={cart.remove}
                  onAdd={cart.add}
                  onKeepFirst={cart.keepFirst}
                  scenario={cart.scenario}
                  setScenario={cart.setScenario}
                  catalog={data}
                />
              </div>
            )}
          </>
        )}
        {tab === "orders" && (
          <OrderSearch
            sales={data.sales}
            filter={filter}
            setFilter={setFilter}
            onlyPending={onlyPending}
            only={setOnlyPending}
            onRefresh={() =>
              act(async () => {
                await reload();
              })
            }
            onOpen={onOpen}
          />
        )}
        {tab === "support" && (
          <OrderSupport
            sales={data.sales}
            issues={issues}
            onOpen={onOpen}
            onSimulate={() => {
              setTab("sale");
              cart.setScenario("activation");
              setNotice("Activation failure selected. Use an eligible line.");
            }}
          />
        )}
        {tab === "knowledge" && (
          <iframe title="Policy search" src="/policies"></iframe>
        )}

        {tab === "activity" && (
          <ActivityLog
            traces={data.traces}
            events={data.events}
            showRuns={showRuns}
            show={setShowRuns}
          />
        )}
        <footer>
          {data.ledger} · {data.executor} · {data.engine} ·{" "}
          {data.mode === "postgres"
            ? "BGE + PostgreSQL"
            : data.mode === "lite"
              ? "BGE + SQLite"
              : "Keyword preview"}{" "}
          <span>Demo plans, prices and inventory</span>
        </footer>
      </main>
      {overlay && (
        <WorkspaceDrawer overlay={overlay} sale={sale} busy={busy} close={close}>
          {overlay === "customers" && (
            <AccountSearch
              canSell={canSell}
              customers={data.customers}
              filter={filter}
              setFilter={setFilter}
              onNew={() => setOverlay("new")}
              pick={pick}
            />
          )}
          {overlay === "new" && (
            <NewAccount
              busy={busy}
              accountName={accountName}
              setName={setName}
              region={region}
              setRegion={setRegion}
              onCreate={onCreate}
            />
          )}
          {overlay === "order" && sale && (
            <OrderDetails
              canSell={canSell}
              canAssist={canAssist}
              canRecover={data.staff.permissions.includes("recover")}
              sale={sale}
              catalog={data}
              busy={busy}
              thinking={copilot.thinking}
              agreed={checkout.agreed}
              agree={checkout.agree}
              decide={decide}
              onLater={() => {
                close();
                setTab("orders");
              }}
              onExplain={() => ask("Diagnose order " + sale.id, sale)}
            />
          )}
          {overlay === "copilot" && (
            <SalesCopilot
              customer={customer}
              context={copilot.diagnosis || cart.selectedLine || "New account"}
              engine={data.engine}
              gemma={copilot.gemma}
              setGemma={copilot.setGemma}
              query={copilot.query}
              setQuery={copilot.setQuery}
              ask={ask}
              thinking={copilot.thinking}
              question={copilot.question}
              runs={runs}
              canSell={canSell}
              onLoad={loadProposal}
            />
          )}
        </WorkspaceDrawer>
      )}
      {(notice || errorMessage) && (
        <button
          role="status"
          className="toast"
          onClick={() => {
            setErrorMessage("");
            setNotice("");
          }}
        >
          {errorMessage ? <TriangleAlert size={17} /> : <Check size={17} />}
          {errorMessage || notice}
          <X size={15} />
        </button>
      )}
    </>
  );
}
