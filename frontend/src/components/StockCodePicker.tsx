import { useQuery } from "@tanstack/react-query";
import { useEffect, useId, useRef, useState } from "react";

import { api, type StockHint } from "@/lib/api";
import { cn } from "@/lib/cn";

type Props = {
  value: string;
  onChange: (code: string) => void;
  placeholder?: string;
  className?: string;
  /** Disable input editing (e.g., when locked to an existing position). */
  disabled?: boolean;
  ariaLabel?: string;
};

/**
 * Lightweight autocomplete: text input + filtered dropdown.
 * Searches /api/stocks/lookup with debouncing. Supports JP / EN / ticker
 * matching. Built without Base UI's combobox (its API isn't stable enough
 * across the rc/alpha versions and we don't need filter virtualization).
 */
export function StockCodePicker({
  value, onChange, placeholder = "US.AAPL / Apple / アップル",
  className, disabled, ariaLabel,
}: Props) {
  const listId = useId();
  const [query, setQuery] = useState(value);
  const [open, setOpen] = useState(false);
  const [highlight, setHighlight] = useState(0);
  const wrapperRef = useRef<HTMLDivElement | null>(null);

  // Keep the visible query in sync if `value` is changed externally.
  useEffect(() => {
    setQuery(value);
  }, [value]);

  // Debounce: only fetch after the user stops typing for 150ms.
  const [debouncedQ, setDebouncedQ] = useState(query);
  useEffect(() => {
    const t = window.setTimeout(() => setDebouncedQ(query), 150);
    return () => window.clearTimeout(t);
  }, [query]);

  const lookupQ = useQuery({
    queryKey: ["stock-lookup", debouncedQ],
    queryFn: () => api.lookupStocks(debouncedQ, 12),
    enabled: open,
    staleTime: 60_000,
  });
  const hits = lookupQ.data?.results ?? [];

  // Close on outside click
  useEffect(() => {
    if (!open) return;
    const onDoc = (e: MouseEvent) => {
      if (wrapperRef.current && !wrapperRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", onDoc);
    return () => document.removeEventListener("mousedown", onDoc);
  }, [open]);

  const pick = (h: StockHint) => {
    setQuery(h.code);
    onChange(h.code);
    setOpen(false);
  };

  return (
    <div ref={wrapperRef} className={cn("relative", className)}>
      <input
        type="text"
        role="combobox"
        aria-expanded={open}
        aria-autocomplete="list"
        aria-controls={listId}
        aria-label={ariaLabel}
        value={query}
        disabled={disabled}
        onChange={(e) => {
          const v = e.target.value;
          setQuery(v);
          onChange(v.toUpperCase().startsWith("US.") ? v.toUpperCase() : v);
          setOpen(true);
          setHighlight(0);
        }}
        onFocus={() => setOpen(true)}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") {
            e.preventDefault();
            setOpen(true);
            setHighlight((h) => Math.min(hits.length - 1, h + 1));
          } else if (e.key === "ArrowUp") {
            e.preventDefault();
            setHighlight((h) => Math.max(0, h - 1));
          } else if (e.key === "Enter" && open && hits[highlight]) {
            e.preventDefault();
            pick(hits[highlight]);
          } else if (e.key === "Escape") {
            setOpen(false);
          }
        }}
        placeholder={placeholder}
        className={cn(
          "w-full rounded bg-bg-elev border border-bg-line px-3 py-2 font-mono",
          "focus:outline-none focus:border-accent/60",
          disabled && "opacity-60 cursor-not-allowed",
        )}
      />

      {open && (
        <ul
          id={listId}
          role="listbox"
          className="absolute z-popover left-0 right-0 mt-1 max-h-72 overflow-auto rounded-md border border-bg-line bg-bg-card shadow-xl"
        >
          {hits.length === 0 && !lookupQ.isLoading && (
            <li className="px-3 py-2 text-xs text-slate-500">
              候補なし。手動でコードを入力（例: <span className="font-mono">US.AAPL</span>）
            </li>
          )}
          {hits.map((h, i) => (
            <li
              key={h.code}
              role="option"
              aria-selected={i === highlight}
              onMouseEnter={() => setHighlight(i)}
              onMouseDown={(e) => {
                e.preventDefault();
                pick(h);
              }}
              className={cn(
                "px-3 py-2 cursor-pointer flex items-baseline gap-3",
                i === highlight && "bg-accent/10",
              )}
            >
              <span className="font-mono text-sm w-20 shrink-0">{h.code}</span>
              <span className="text-sm text-slate-200 truncate">{h.name_en}</span>
              {h.name_ja && (
                <span className="text-xs text-slate-500 truncate">{h.name_ja}</span>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
