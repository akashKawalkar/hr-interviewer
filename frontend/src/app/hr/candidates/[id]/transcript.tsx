"use client";

import { useEffect, useRef, useState } from "react";

import { hrHeaders } from "@/lib/hr";

export type TranscriptMessage = {
  id: number;
  sender: "agent" | "candidate";
  content: string;
  response_ms: number | null;
  first_key_ms: number | null;
  think_seconds: number | null;
  spoken: boolean;
  has_audio: boolean;
  corrections?: { heard: string; fixed: string }[];
};

/** The message a quote was clicked for. `at` changes with each click, so it can be clicked again. */
export type Selected = { id: number; quote: string; at: number } | null;

const seconds = (ms: number) => `${Math.round(ms / 1000)} s`;

/** The text with the first match highlighted, ignoring capitals. */
function Marked({ text, find }: { text: string; find: string }) {
  const wanted = find.replace(/^[\s".]+|[\s".]+$/g, "");
  const at = wanted ? text.toLowerCase().indexOf(wanted.toLowerCase()) : -1;
  if (at < 0) return text;
  return (
    <>
      {text.slice(0, at)}
      <mark className="rounded bg-warn-soft text-ink ring-1 ring-warn">{text.slice(at, at + wanted.length)}</mark>
      {text.slice(at + wanted.length)}
    </>
  );
}

/** Plays the candidate's own recording, so a mishearing can be checked. */
function Recording({ url }: { url: string }) {
  const [source, setSource] = useState("");
  const [state, setState] = useState<"idle" | "loading" | "failed">("idle");

  useEffect(
    () => () => {
      if (source) URL.revokeObjectURL(source);
    },
    [source],
  );

  async function load() {
    setState("loading");
    try {
      // The recording needs the passcode header, so it cannot be a plain link.
      const response = await fetch(url, { headers: hrHeaders() });
      if (!response.ok) throw new Error();
      setSource(URL.createObjectURL(await response.blob()));
    } catch {
      setState("failed");
    }
  }

  if (source) return <audio controls autoPlay src={source} className="mt-2 h-8 w-full" />;
  return (
    <button onClick={load} disabled={state === "loading"} className="mt-1 text-sm underline">
      {state === "loading" ? "Loading…" : state === "failed" ? "Could not load. Retry" : "▶ Play answer"}
    </button>
  );
}

export function Transcript({
  url,
  name,
  messages,
  selected,
}: {
  url: string;
  name: string;
  messages: TranscriptMessage[];
  selected: Selected;
}) {
  const [search, setSearch] = useState("");
  const [seen, setSeen] = useState<Selected>(null);
  const box = useRef<HTMLDivElement>(null);

  // A clicked quote must not stay hidden by the search.
  if (selected !== seen) {
    setSeen(selected);
    if (selected) setSearch("");
  }

  useEffect(() => {
    const list = box.current;
    const item = selected && document.getElementById(`m${selected.id}`);
    if (!list || !item) return;
    // Side by side the list scrolls by itself; stacked, the page has to scroll.
    if (list.scrollHeight > list.clientHeight) {
      list.scrollTo({ top: item.offsetTop - 16, behavior: "smooth" });
    } else {
      item.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }, [selected]);

  const wanted = search.trim().toLowerCase();
  const shown = messages.filter((m) => m.content.toLowerCase().includes(wanted));

  return (
    <section className="card mt-6 flex flex-col p-4 lg:sticky lg:top-4 lg:max-h-[calc(100vh-2rem)]">
      <h2 className="font-semibold">Transcript</h2>
      <p className="text-sm text-muted">Response times are shown for context and are not scored.</p>
      <input
        type="search"
        aria-label="Search the transcript"
        placeholder="Search the transcript"
        value={search}
        onChange={(e) => setSearch(e.target.value)}
        className="field mt-2"
      />
      {wanted && (
        <p className="mt-1 text-sm text-muted">
          {shown.length} of {messages.length} messages
        </p>
      )}
      <div ref={box} className="relative mt-1 overflow-y-auto pr-1">
        {shown.map((m) => (
          <div
            key={m.id}
            id={`m${m.id}`}
            className={`mt-3 rounded-xl p-3 ${m.sender === "candidate" ? "bg-pill" : ""} ${
              selected?.id === m.id ? "ring-2 ring-warn ring-inset" : ""
            }`}
          >
            <p className="text-sm text-muted">
              {m.sender === "candidate" ? name : "Interviewer"}
              {m.response_ms !== null && ` · answered in ${seconds(m.response_ms)}`}
              {m.first_key_ms !== null &&
                `, started ${m.spoken ? "speaking" : "typing"} after ${seconds(m.first_key_ms)}`}
            </p>
            <p className="whitespace-pre-wrap">
              <Marked text={m.content} find={wanted || (selected?.id === m.id ? selected.quote : "")} />
            </p>
            {!!m.corrections?.length && (
              <p className="text-sm text-muted">
                Corrected by the candidate:{" "}
                {m.corrections.map((c, i) => (
                  <span key={i} className="mr-3">
                    <s>{c.heard}</s> → {c.fixed || "removed"}
                  </span>
                ))}
              </p>
            )}
            {m.has_audio && <Recording url={`${url}/answers/${m.id}/audio`} />}
          </div>
        ))}
      </div>
    </section>
  );
}
