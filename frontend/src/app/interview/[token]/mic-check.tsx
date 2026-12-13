"use client";

import { useEffect, useRef, useState } from "react";

import { type Mic, openMic } from "./mic";

/** Asks the candidate to say something before starting: a dead mic looks like silence. */
export function MicCheck({ onResult }: { onResult: (works: boolean) => void }) {
  const [status, setStatus] = useState<"idle" | "waiting" | "heard" | "blocked">("idle");
  const mic = useRef<Mic | null>(null);
  const gone = useRef(false);

  useEffect(() => {
    gone.current = false;
    return () => {
      gone.current = true;
      mic.current?.destroy();
    };
  }, []);

  async function check() {
    setStatus("waiting");
    try {
      const opened = await openMic({
        onStart: () => {
          setStatus("heard");
          onResult(true);
          mic.current?.destroy();
          mic.current = null;
        },
        onEnd: () => {},
      });
      if (gone.current) opened.destroy();
      else mic.current = opened;
    } catch {
      setStatus("blocked");
    }
  }

  return (
    <div className="mt-4 rounded border border-zinc-300 p-3">
      {status === "idle" && (
        <button onClick={check} className="underline">
          Check my microphone
        </button>
      )}
      {status === "waiting" && <p>Allow the microphone if asked, then say “hello”…</p>}
      {status === "heard" && <p>I can hear you.</p>}
      {status === "blocked" && (
        <p role="alert">
          The microphone could not be opened. Allow it in the address bar, then reload the page.
        </p>
      )}
    </div>
  );
}
