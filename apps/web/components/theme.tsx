"use client";

import { Moon, Sun } from "lucide-react";
import { useSyncExternalStore } from "react";

const key = "nextmove.theme";
const media = "(prefers-color-scheme: dark)";
const event = "nextmove-theme";
function theme() {
  return document.documentElement.dataset.theme ?? (window.matchMedia(media).matches ? "dark" : "light");
}
function subscribe(listener: () => void) {
  const system = window.matchMedia(media);
  system.addEventListener("change", listener);
  window.addEventListener(event, listener);
  return () => {
    system.removeEventListener("change", listener);
    window.removeEventListener(event, listener);
  };
}

export function ThemeButton() {
  const dark = useSyncExternalStore(subscribe, theme, () => "light") === "dark";
  return <button type="button" className="icon-button" aria-label={dark ? "Use light theme" : "Use dark theme"} title={dark ? "Use light theme" : "Use dark theme"} onClick={() => {
    const next = dark ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem(key, next); } catch {}
    window.dispatchEvent(new Event(event));
  }}>{dark ? <Sun size={17} /> : <Moon size={17} />}</button>;
}

