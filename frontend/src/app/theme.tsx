"use client";

const STORED = "theme";

/** Runs before the first paint, so a light-mode user never sees a dark flash. */
const SCRIPT = `try{if(localStorage.getItem("${STORED}")==="light")document.documentElement.dataset.theme="light"}catch{}`;

export function ThemeScript() {
  return (
    <script
      // React warns about scripts it renders in the browser; this one only has to run from the server.
      type={typeof window === "undefined" ? "text/javascript" : "text/plain"}
      suppressHydrationWarning
      dangerouslySetInnerHTML={{ __html: SCRIPT }}
    />
  );
}

function toggle() {
  const root = document.documentElement;
  const next = root.dataset.theme === "light" ? "dark" : "light";
  root.dataset.theme = next;
  try {
    localStorage.setItem(STORED, next);
  } catch {
    // Private windows may refuse; the choice then lasts until the next reload.
  }
}

/** The label comes from CSS, so it is right from the first paint. */
export function ThemeToggle() {
  return (
    <button
      onClick={toggle}
      aria-label="Switch between light and dark mode"
      className="fixed top-3 right-4 z-10 rounded-full border border-line bg-card px-3 py-1 text-sm"
    >
      <span className="in-data-[theme=light]:hidden">☀ Light</span>
      <span className="hidden in-data-[theme=light]:inline">☾ Dark</span>
    </button>
  );
}
