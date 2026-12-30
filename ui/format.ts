// Formats API amounts in cents, timestamps in Unix seconds and ledger status strings for display.

export const usd = (n: number) =>
  new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: n % 100 ? 2 : 0,
  }).format(n / 100);
export const stamp = (s: number) =>
  new Date(s * 1000).toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
export const state = (s: string) => s.replaceAll("_", " ").toLowerCase();
