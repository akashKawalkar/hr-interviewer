"use client";

import { FormEvent, KeyboardEvent, useEffect, useRef, useState } from "react";

import { api, errorText } from "@/lib/api";

import type { State } from "./page";
import { SalaryInput, toRupees } from "./salary-input";
import { type SpokenAnswer, Voice } from "./voice";

type Answer =
  | { text: string }
  | SpokenAnswer
  | { unclear_audio: true }
  | { no_answer: true }
  | { salary: { current_ctc: number; expected_ctc: number } };

type Props = {
  url: string;
  sessionKey: string;
  state: State;
  onState: (state: State) => void;
  /** The page was reloaded mid-interview, so we do not know when the question first appeared. */
  resumed: boolean;
};

const button = "rounded bg-zinc-900 px-4 py-2 text-white disabled:opacity-50";

export function Chat({ url, sessionKey, state, onState, resumed }: Props) {
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState<string | null>(null); // the answer on its way
  const [error, setError] = useState("");
  const [typing, setTyping] = useState(false);
  const [note, setNote] = useState("");
  const messageId = useRef<string | null>(null); // kept for a retry, so nothing is saved twice
  const shownAt = useRef<number | null>(null);
  const firstKeyAt = useRef<number | null>(null);
  const skipTiming = useRef(resumed);
  const end = useRef<HTMLDivElement>(null);
  const count = state.messages.length;

  // A new question is on screen: start timing the answer.
  useEffect(() => {
    shownAt.current = skipTiming.current ? null : performance.now();
    skipTiming.current = false;
    firstKeyAt.current = null;
  }, [count]);

  useEffect(() => {
    end.current?.scrollIntoView({ behavior: "smooth" });
  }, [count, sending]);

  function noteTyping() {
    firstKeyAt.current ??= performance.now();
  }

  const since = (time: number | null) =>
    time === null || shownAt.current === null ? null : Math.max(0, Math.round(time - shownAt.current));

  /** The one way an answer is sent. Voice will use it too. */
  async function send(answer: Answer, preview: string): Promise<boolean> {
    const id = (messageId.current ??= crypto.randomUUID());
    const headers = { "Content-Type": "application/json", "X-Session-Key": sessionKey };
    const saved = (next: State) => next.messages.some((m) => m.client_msg_id === id);
    let delivered = false;
    const accept = (next: State) => {
      onState(next);
      delivered = saved(next);
      if (saved(next)) {
        messageId.current = null;
        setDraft("");
      }
    };
    setError("");
    setSending(preview);
    try {
      accept(
        await api<State>(`${url}/messages`, {
          method: "POST",
          headers,
          body: JSON.stringify({
            client_msg_id: id,
            ...answer,
            first_key_ms: since(firstKeyAt.current),
            response_ms: since(performance.now()),
          }),
        }),
      );
    } catch (e) {
      setError(errorText(e));
      // The answer may have been saved before the failure, so ask what the server has.
      await api<State>(url, { headers })
        .then(accept)
        .catch(() => {});
    } finally {
      setSending(null);
    }
    return delivered;
  }

  function sendText() {
    const text = draft.trim();
    if (text && !sending) send({ text }, text);
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      sendText();
    }
  }

  function sendSalary(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const salary = {
      current_ctc: toRupees(String(data.get("current_ctc"))),
      expected_ctc: toRupees(String(data.get("expected_ctc"))),
    };
    send({ salary }, "Salary figures");
  }

  const bubble = "max-w-[85%] whitespace-pre-wrap break-words rounded-lg px-4 py-2";
  const mine = `${bubble} self-end bg-zinc-900 text-white`;

  return (
    <section className="mt-6">
      <div className="flex flex-col gap-3" aria-live="polite">
        {state.messages.map((m, i) => (
          <p key={i} className={m.sender === "agent" ? `${bubble} self-start bg-zinc-100` : mine}>
            {m.content}
          </p>
        ))}
        {sending && <p className={`${mine} opacity-60`}>{sending}</p>}
        {sending && <p className="text-sm text-zinc-500">The interviewer is replying…</p>}
      </div>

      {error && (
        <p role="alert" className="mt-4 rounded border border-red-300 bg-red-50 p-3">
          {error}
        </p>
      )}

      <Voice
        url={url}
        sessionKey={sessionKey}
        state={state}
        onState={onState}
        sending={sending !== null}
        typing={typing && state.allow_typing}
        onTyping={(next, why) => {
          setTyping(next);
          setNote(why ?? "");
        }}
        onSpoken={(spoken) => send(spoken, spoken.text)}
        onSkipUnclear={() => send({ unclear_audio: true }, "Skipped")}
        onSilent={() => send({ no_answer: true }, "No answer")}
        // The answer is timed from when the interviewer stops speaking.
        onListening={() => {
          shownAt.current = performance.now();
          firstKeyAt.current = null;
        }}
        onSpeechStart={noteTyping}
      />
      {note && <p className="mt-3 text-sm text-amber-700">{note}</p>}

      {state.input === "text" && typing && state.allow_typing && (
        <div className="mt-4 flex items-end gap-3">
          <textarea
            aria-label="Your answer"
            placeholder="Type your answer. Shift+Enter starts a new line."
            rows={3}
            maxLength={4000}
            autoFocus
            value={draft}
            readOnly={sending !== null}
            onKeyDown={onKeyDown}
            onChange={(e) => {
              noteTyping();
              messageId.current = null;
              setDraft(e.target.value);
            }}
            className="w-full rounded border border-zinc-300 px-3 py-2"
          />
          <button onClick={sendText} disabled={!!sending || !draft.trim()} className={button}>
            Send
          </button>
        </div>
      )}

      {state.input === "salary" && (
        <form onSubmit={sendSalary} onInput={noteTyping} className="mt-4 space-y-4">
          <SalaryInput name="current_ctc" label="Current salary, 0 if none" min={0} />
          <SalaryInput name="expected_ctc" label="Expected salary" min={0.01} />
          <button disabled={!!sending} className={button}>
            Send
          </button>
        </form>
      )}

      {state.step === "closed" && (
        <p className="mt-6 text-zinc-500">The interview has ended. You can close this tab.</p>
      )}
      <div ref={end} />
    </section>
  );
}
