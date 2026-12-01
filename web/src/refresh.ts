import { createContext } from "react";
import type { RefreshStatus } from "./format";

export type Refresh = {
  status: RefreshStatus | null;
  /** Hand the app the status returned by a request that may have started a job, so it polls. */
  report: (status: RefreshStatus) => void;
};

export const RefreshContext = createContext<Refresh>({ status: null, report: () => undefined });

export async function startHistoryDownload(years: number): Promise<RefreshStatus & { started: boolean }> {
  const response = await fetch("/api/refresh/history", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ years }),
  });
  if (!response.ok) throw new Error("History download request failed");
  return response.json();
}
