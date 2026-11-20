export function formatAsOf(dataAsOf: string | null): string {
  if (!dataAsOf) return "No data yet";
  const [year, month, day] = dataAsOf.split("-").map(Number);
  const label = new Date(Date.UTC(year, month - 1, day)).toLocaleDateString("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
  return `Data as of ${label}`;
}
