"use client";

import { useEffect, useState } from "react";

type Health = {
  status: "ok" | "setup_needed";
  missing_keys: string[];
  voice_enabled: boolean;
};

export function SetupStatus() {
  const [health, setHealth] = useState<Health | "loading" | "offline">("loading");

  useEffect(() => {
    fetch("/api/health")
      .then((response) => {
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.json() as Promise<Health>;
      })
      .then(setHealth)
      .catch(() => setHealth("offline"));
  }, []);

  if (health === "loading") {
    return <p className="mt-8 text-muted">Checking setup…</p>;
  }
  if (health === "offline") {
    return (
      <p role="alert" className="mt-8 alert">
        The Python backend is not running. Start it, then refresh this page.
      </p>
    );
  }
  if (health.missing_keys.length > 0) {
    return (
      <div role="alert" className="mt-8 note">
        <p>
          Add these to <code>backend/.env</code>, then restart the backend:
        </p>
        <ul className="mt-2 list-disc pl-6 font-mono text-sm">
          {health.missing_keys.map((name) => (
            <li key={name}>{name}</li>
          ))}
        </ul>
      </div>
    );
  }
  return (
    <p className="mt-8 rounded-xl border border-ok/40 bg-chip p-3 text-chip-ink">
      All required keys are filled in. Voice is {health.voice_enabled ? "on" : "off"}.
    </p>
  );
}
