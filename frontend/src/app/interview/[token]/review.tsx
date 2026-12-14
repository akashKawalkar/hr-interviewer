"use client";

import { type FormEvent, Fragment, useEffect, useRef, useState } from "react";

import { api, errorText } from "@/lib/api";

type Answer = { id: number; question: string; text: string };
type Sheet = { seconds_left: number; answers: Answer[] };
type Change = { message_id: number; start: number; count: number; fixed: string };
type Picked = { message_id: number; start: number; count: number; heard: string };

const MAX_PICKED = 12; // words replaced at once: a correction, not a rewrite
const MAX_CHANGES = 30;

/** After the interview: one timed chance to correct words that were misheard. */
export function Review({
  url,
  sessionKey,
  onDone,
}: {
  url: string;
  sessionKey: string;
  onDone: () => void;
}) {
  const [sheet, setSheet] = useState<Sheet | null>(null);
  const [changes, setChanges] = useState<Change[]>([]);
  const [picked, setPicked] = useState<Picked | null>(null);
  const [left, setLeft] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const sent = useRef(false);

  const post = <T,>(path: string, body?: object) =>
    api<T>(`${url}/review${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Session-Key": sessionKey },
      body: body && JSON.stringify(body),
    });

  async function send() {
    if (sent.current) return;
    sent.current = true;
    setBusy(true);
    setError("");
    try {
      await post("", { changes });
      onDone();
    } catch (e) {
      sent.current = false;
      setBusy(false);
      setError(errorText(e));
    }
  }

  // The timer outlives many renders and must send the latest changes.
  const sendRef = useRef(send);
  useEffect(() => {
    sendRef.current = send;
  });

  useEffect(() => {
    let timer: ReturnType<typeof setInterval> | undefined;
    let gone = false;
    post<Sheet>("/open")
      .then((opened) => {
        if (gone) return;
        setSheet(opened);
        const end = performance.now() + opened.seconds_left * 1000;
        const tick = () => {
          const seconds = Math.max(0, Math.ceil((end - performance.now()) / 1000));
          setLeft(seconds);
          if (seconds > 0) return;
          clearInterval(timer);
          void sendRef.current();
        };
        timer = setInterval(tick, 500);
        tick();
      })
      .catch(() => {
        if (!gone) onDone(); // too late, or nothing to check
      });
    return () => {
      gone = true;
      clearInterval(timer);
    };
    // Opens once.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function replace(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!picked) return;
    const fixed = String(new FormData(event.currentTarget).get("replacement")).trim();
    const { message_id, start, count, heard } = picked;
    if (fixed !== heard) {
      setChanges((old) => [...old, { message_id, start, count, fixed }]);
    }
    setPicked(null);
  }

  if (!sheet) {
    return (
      <main className="mx-auto w-full max-w-2xl px-6 py-16">
        <p className="text-muted">Loading your answers…</p>
      </main>
    );
  }

  const time =
    left === null ? "" : `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`;

  return (
    <main className="mx-auto w-full max-w-2xl px-6 pb-16">
      <div
        className="sticky top-0 z-10 -mx-2 space-y-2 border-b border-line px-2 py-4"
        style={{ background: "var(--solid)" }}
      >
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="mr-auto text-xl font-semibold">Check the words we heard</h1>
          <span className="text-lg tabular-nums" role="timer">
            {time}
          </span>
          <button onClick={() => void send()} disabled={busy} className="btn">
            {busy ? "Sending…" : "I'm done"}
          </button>
        </div>
        <p className="note text-sm">
          Only fix words that were heard wrong. Do not change your answer. Every change is checked,
          and changes to what you said are reported to HR.
        </p>
        <p className="text-sm text-muted">
          Click a word, or drag over several. When the time ends, your corrections are sent.
        </p>
        {error && (
          <p role="alert" className="alert text-sm">
            {error}
          </p>
        )}
        {picked && (
          <form
            key={`${picked.message_id}-${picked.start}-${picked.count}`}
            onSubmit={replace}
            onKeyDown={(e) => e.key === "Escape" && setPicked(null)}
            className="card space-y-2 p-3 text-sm"
          >
            <label className="block">
              Replace “{picked.heard}” with
              <input
                name="replacement"
                defaultValue={picked.heard}
                maxLength={100}
                autoFocus
                onFocus={(e) => e.target.select()}
                className="field"
              />
            </label>
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setPicked(null)} className="btn-plain py-1">
                Cancel
              </button>
              <button className="btn py-1">Replace</button>
            </div>
          </form>
        )}
      </div>

      {sheet.answers.map((answer) => (
        <section key={answer.id} className="mt-6">
          <p className="text-sm whitespace-pre-wrap text-muted">{answer.question}</p>
          <Words
            answer={answer}
            changes={changes.filter((c) => c.message_id === answer.id)}
            picked={picked?.message_id === answer.id ? picked : null}
            onPick={(start, count, heard) => {
              if (changes.length < MAX_CHANGES) {
                setPicked({ message_id: answer.id, start, count, heard });
              }
            }}
            onUndo={(change) => setChanges((old) => old.filter((c) => c !== change))}
          />
        </section>
      ))}
    </main>
  );
}

/** One answer. Words already corrected show old and new, and a click takes the change back. */
function Words({
  answer,
  changes,
  picked,
  onPick,
  onUndo,
}: {
  answer: Answer;
  changes: Change[];
  picked: Picked | null;
  onPick: (start: number, count: number, heard: string) => void;
  onUndo: (change: Change) => void;
}) {
  const box = useRef<HTMLParagraphElement>(null);
  const all = answer.text.split(/\s+/).filter(Boolean);
  const changed = (index: number) =>
    changes.find((c) => index >= c.start && index < c.start + c.count);

  /** Takes the words from `first` to `last`, stopping short of any already corrected. */
  function pick(first: number, last: number) {
    let end = first;
    while (end <= last && end - first < MAX_PICKED && !changed(end)) end++;
    if (end > first) onPick(first, end - first, all.slice(first, end).join(" "));
  }

  /** Which words the mouse dragged over, or the one it was clicked on. */
  function finishSelecting(target: EventTarget) {
    const spans = [...(box.current?.querySelectorAll<HTMLElement>("[data-word]") ?? [])];
    const selection = window.getSelection();
    let chosen: HTMLElement[] = [];
    if (selection && !selection.isCollapsed) {
      const range = selection.getRangeAt(0);
      chosen = spans.filter((span) => {
        const word = document.createRange();
        word.selectNodeContents(span);
        return (
          range.compareBoundaryPoints(Range.END_TO_START, word) < 0 &&
          range.compareBoundaryPoints(Range.START_TO_END, word) > 0
        );
      });
    } else {
      chosen = spans.filter((span) => span === target);
    }
    if (!chosen.length) return;
    pick(Number(chosen[0].dataset.word), Number(chosen[chosen.length - 1].dataset.word));
    selection?.removeAllRanges();
  }

  return (
    <p
      ref={box}
      onMouseUp={(e) => finishSelecting(e.target)}
      className="mt-1 cursor-text rounded-2xl bg-pill px-4 py-3 break-words"
    >
      {all.map((word, index) => {
        const change = changed(index);
        if (change) {
          if (index !== change.start) return null;
          return (
            <Fragment key={index}>
              <button
                onClick={() => onUndo(change)}
                title="Undo this correction"
                className="rounded bg-warn-soft px-1"
              >
                <s>{all.slice(index, index + change.count).join(" ")}</s>{" "}
                {change.fixed || "removed"} ✕
              </button>{" "}
            </Fragment>
          );
        }
        const marked = picked && index >= picked.start && index < picked.start + picked.count;
        return (
          <Fragment key={index}>
            <span
              data-word={index}
              role="button"
              tabIndex={0}
              onKeyDown={(e) => {
                if (e.key !== "Enter") return;
                e.preventDefault();
                pick(index, index);
              }}
              className={`rounded hover:underline ${marked ? "bg-warn-soft" : ""}`}
            >
              {word}
            </span>{" "}
          </Fragment>
        );
      })}
    </p>
  );
}
