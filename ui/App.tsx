// Owns the workspace state and coordinates customer selection, cart editing, checkout and Copilot.

import { X, Check, TriangleAlert, Radio } from "lucide-react";
import { Drawer, type Overlay } from "./layout/Drawer";
import { Navigation, PageHeading, type Tab } from "./layout/Navigation";
import type { Data, Customer, Item, Sale } from "./types";
import { useCallback, useEffect, useState } from "react";
import { pending } from "./orders/Status";
import { Verification } from "./customers/Verification";
import { api, setVerification } from "./api";
import { Configuration } from "./sales/Configuration";
import { SaleSummary } from "./sales/SaleSummary";
import { Profile } from "./customers/Profile";
import { CustomerSearch } from "./customers/CustomerSearch";
import { NewAccount } from "./customers/NewAccount";
import { OrderDetails } from "./orders/OrderDetails";
import { Orders } from "./orders/Orders";
import { Support } from "./orders/Support";
import { ActivityLog } from "./activity/ActivityLog";
import { SalesCopilot } from "./copilot/SalesCopilot";

import { useCart } from "./sales/useCart";
import { useCheckout } from "./orders/useCheckout";
import { useCopilot } from "./copilot/useCopilot";

const DEFAULT_ACCOUNT = "AC-1001";

export function App() {
  const [data, setData] = useState<Data | null>(null);
  const [customerId, setCustomerId] = useState(DEFAULT_ACCOUNT);
  const [pendingAccount, setPendingAccount] = useState("");
  const [tab, setTab] = useState<Tab>("sale");
  const [overlay, setOverlay] = useState<Overlay | "">("");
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
    const snapshot = await api<Data>(path);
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
  const cart = useCart(customerId, customer, canSell, data?.sales.length);
  const checkout = useCheckout({
    orderOpen: overlay === "order",
    showOrder: () => setOverlay("order"),
    refreshStore: reload,
    reportError: setErrorMessage,
  });
  const { sale, agree } = checkout;
  const copilot = useCopilot(copilotEnabled, customerId, runs);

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
  const issues = data.sales.filter((order) => pending.includes(order.state));

  function pick(nextCustomer: Customer) {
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

  async function ask(text: string, target?: Sale) {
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
        const result = await api<{ verification: string }>("verify", {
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
      const created = await api<Customer>("customers", {
        name: accountName,
        region,
      });
      await reload();
      pick(created);
      setName("");
    });
  }

  function loadProposal(rows: Item[], run: string) {
    cart.loadProposal(rows, run);
    if (rows[0].line) copilot.selectLine(rows[0].line);
    setTab("sale");
    close();
  }

  return (
    <>
      <Navigation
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
            <Profile
              customer={customer}
              setOverlay={setOverlay}
              canSell={canSell}
            />
            {customer.masked ? (
              <Verification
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
                <Configuration
                  customer={customer}
                  catalog={data}
                  active={cart.active}
                  action={cart.changeAction}
                  update={cart.update}
                  setLine={selectLine}
                />
                <SaleSummary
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
                  scenarios={data.scenarios}
                />
              </div>
            )}
          </>
        )}
        {tab === "orders" && (
          <Orders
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
          <Support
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
          <span>Independent retail simulator</span>
        </footer>
      </main>
      {overlay && (
        <Drawer overlay={overlay} sale={sale} busy={busy} close={close}>
          {overlay === "customers" && (
            <CustomerSearch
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
              scenarios={data.scenarios}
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
        </Drawer>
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
