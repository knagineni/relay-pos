// Sends same-origin API requests, attaches the in-memory verification reference and handles staff sign-in redirects.

let verification = "";
export const isLocal = ["localhost", "127.0.0.1", "[::1]"].includes(location.hostname);
export function setVerification(value: string) {
  verification = value;
}

export async function workspaceRequest<T>(url: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  if (verification) headers["X-Verification"] = verification;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const payload = JSON.stringify(body);
  let r: Response;
  try {
    r = await fetch("/api/" + url, {
      method: body === undefined ? "GET" : "POST",
      headers,
      body: payload,
    });
  } catch {
    const help = isLocal
      ? "Check that the local Relay server is running."
      : "Check your connection to the store.";
    const next = /^sales\/.+\/(decision|recover)$/.test(url)
      ? "Check Orders before retrying."
      : "Try again once connected.";
    throw new Error(`Cannot reach Relay. ${help} ${next}`);
  }
  if (r.status === 401) {
    if (r.headers.get("X-Login-URL") === "/auth/login") {
      location.assign("/auth/login");
      throw new Error("Opening staff sign-in.");
    }
    throw new Error("Reload the page and sign in with your staff account.");
  }
  const result = await r.json().catch(() => {
    throw new Error("Relay did not return a complete response. Check the store connection.");
  });
  if (!r.ok)
    throw new Error(
      typeof result.detail === "string"
        ? result.detail
        : "Check the selected account, line and cart.",
    );
  return result;
}
