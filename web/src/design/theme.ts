import { useEffect, useState } from "react";

export type ThemeChoice = "light" | "dark";

const KEY = "otx-theme";
const EVENT = "otx-theme";

export function storedTheme(): ThemeChoice {
  try {
    return localStorage.getItem(KEY) === "dark" ? "dark" : "light";
  } catch {
    return "light";
  }
}

/** Apply a choice to the page and remember it. Light is the default. */
export function applyTheme(choice: ThemeChoice): void {
  document.documentElement.setAttribute("data-theme", choice);
  try {
    localStorage.setItem(KEY, choice);
  } catch {
    // Private mode: the choice lasts until reload.
  }
  window.dispatchEvent(new Event(EVENT));
}

export function resolvedTheme(): ThemeChoice {
  return document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light";
}

/** Read a token such as "c-up" from the page, so canvas code uses the same colours as CSS. */
export function token(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(`--${name}`).trim();
}

/** Re-renders when the theme changes, and returns which one is active. */
export function useTheme(): ThemeChoice {
  const [theme, setTheme] = useState(resolvedTheme);
  useEffect(() => {
    const update = () => setTheme(resolvedTheme());
    window.addEventListener(EVENT, update);
    return () => window.removeEventListener(EVENT, update);
  }, []);
  return theme;
}

