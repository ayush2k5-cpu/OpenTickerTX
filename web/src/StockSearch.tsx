import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import { useNavigate } from "react-router";

type Instrument = { symbol: string; name: string | null };
type SearchResult = { term: string; matches: Instrument[]; failed: boolean };

export default function StockSearch() {
  const navigate = useNavigate();
  const listId = useId();
  const list = useRef<HTMLUListElement>(null);
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const [result, setResult] = useState<SearchResult | null>(null);
  const term = query.trim();
  const current = result?.term === term ? result : null;
  const matches = current?.matches ?? [];
  const expanded = open && matches.length > 0;

  useEffect(() => {
    if (!open || !term) return;
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      try {
        const response = await fetch(`/api/search?${new URLSearchParams({ q: term })}`, {
          signal: controller.signal,
        });
        if (!response.ok) throw new Error("Stock search failed");
        const matches: Instrument[] = await response.json();
        if (!controller.signal.aborted) {
          setActive(-1);
          setResult({ term, matches, failed: false });
        }
      } catch {
        if (!controller.signal.aborted) setResult({ term, matches: [], failed: true });
      }
    }, 180);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [open, term]);

  useEffect(() => {
    if (expanded && active >= 0) {
      list.current?.children[active]?.scrollIntoView({ block: "nearest" });
    }
  }, [active, expanded]);

  function select(symbol: string) {
    setQuery("");
    setResult(null);
    setOpen(false);
    setActive(-1);
    navigate(`/stock/${encodeURIComponent(symbol)}`);
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.nativeEvent.isComposing) return;
    switch (event.key) {
      case "ArrowDown":
      case "ArrowUp":
        if (!term) return;
        event.preventDefault();
        setOpen(true);
        if (matches.length) {
          setActive((index) => {
            if (event.key === "ArrowDown") return (index + 1) % matches.length;
            return index <= 0 ? matches.length - 1 : index - 1;
          });
        }
        break;
      case "Enter":
        if (expanded) {
          event.preventDefault();
          select(matches[Math.max(active, 0)].symbol);
        }
        break;
      case "Escape":
        if (open) {
          event.preventDefault();
          setOpen(false);
          setActive(-1);
        }
        break;
    }
  }

  return (
    <div className="stock-search">
      <input
        className="search"
        type="search"
        role="combobox"
        aria-label="Search stocks by symbol or name"
        aria-autocomplete="list"
        aria-expanded={expanded}
        aria-controls={expanded ? listId : undefined}
        aria-activedescendant={expanded && active >= 0 ? `${listId}-${active}` : undefined}
        placeholder="Search by symbol or name"
        autoComplete="off"
        value={query}
        onChange={(event) => {
          setQuery(event.target.value);
          setActive(-1);
          setOpen(true);
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => {
          setOpen(false);
          setActive(-1);
        }}
        onKeyDown={onKeyDown}
      />
      {expanded && (
        <ul className="search-popup" role="listbox" aria-label="Stocks" id={listId} ref={list}>
          {matches.map(({ symbol, name }, index) => (
            <li
              key={symbol}
              id={`${listId}-${index}`}
              role="option"
              aria-selected={index === active}
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => select(symbol)}
            >
              <strong>{symbol}</strong>
              {name && name !== symbol && <span>{name}</span>}
            </li>
          ))}
        </ul>
      )}
      {open && term && !expanded && (
        <div className="search-popup search-status" role="status">
          {!current ? "Searching…" : current.failed ? "Search unavailable" : "No stocks found"}
        </div>
      )}
    </div>
  );
}
