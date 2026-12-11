import type { ZerodhaState } from "./portfolio";

export function zerodhaNotice(state: ZerodhaState, result: string | null): string {
  if (state === "live") return "Showing live Zerodha holdings. Nothing from Zerodha is saved.";
  if (state === "expired") return "The Zerodha login has ended. Connect again to see live holdings.";
  if (state === "unavailable") return "Zerodha could not be read, so your saved holdings are shown.";
  if (result === "failed") return "Zerodha did not accept the login. Check your key and secret, then try again.";
  return "";
}

export const redirectAddress = (port: string) =>
  `http://127.0.0.1:${port || "80"}/api/zerodha/callback`;

async function send(path: string, method: "GET" | "PUT" | "POST" | "DELETE", body?: object) {
  const fallback = "Could not reach the app. Try again.";
  let response: Response;
  try {
    response = await fetch(`/api/zerodha${path}`, {
      method,
      ...(body && { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
    });
  } catch {
    throw new Error(fallback);
  }
  if (response.ok) return response;
  const reply = await response.json().catch(() => null);
  throw new Error(typeof reply?.detail === "string" ? reply.detail : fallback);
}

export const zerodhaState = async (): Promise<ZerodhaState> => (await (await send("", "GET")).json()).state;
export const saveZerodhaKey = async (api_key: string, api_secret: string) => {
  await send("/key", "PUT", { api_key, api_secret });
};
export const removeZerodhaKey = async () => {
  await send("/key", "DELETE");
};
export const sendRequestToken = async (request_token: string) => {
  await send("/token", "POST", { request_token });
};
export const disconnectZerodha = async () => {
  await send("/disconnect", "POST");
};
