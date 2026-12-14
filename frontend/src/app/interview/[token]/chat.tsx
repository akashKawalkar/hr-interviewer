"use client";

import {
  FormEvent,
  KeyboardEvent,
  useEffect,
  useRef,
  useState,
} from "react";

import { api, errorText } from "@/lib/api";

import type { State } from "./page";
import { split } from "./reveal";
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
  /** The goodbye has been said. */
  onEnded: () => void;
};

export function Chat({ url, sessionKey, state, onState, resumed, onEnded }: Props) {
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
  // The newest question appears as it is spoken.
  const [spoken, setSpoken] = useState({ index: -1, words: 0 });
  const [draftHeard, setDraftHeard] = useState<{ words: string; countdown: number | null }>({
    words: "",
    countdown: null,
  });
  const shown = spoken.index === count - 1 ? spoken.words : 0;

  // A new question is on screen: start timing the answer.
  useEffect(() => {
    shownAt.current = skipTiming.current ? null : performance.now();
    skipTiming.current = false;
    firstKeyAt.current = null;
  }, [count]);

  useEffect(() => {
    end.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [count, sending, shown, draftHeard.words]);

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

  const bubble = "max-w-[90%] shrink-0 whitespace-pre-wrap break-words rounded-2xl px-4 py-2 text-sm";
  const theirs = `${bubble} self-start bg-pill`;
  const mine = `${bubble} self-end bg-accent text-accent-ink`;
  const { words, countdown } = draftHeard;

  return (
    <section className="grid min-h-0 flex-1 gap-4 md:grid-cols-[minmax(0,1fr)_24rem] md:grid-rows-[minmax(0,1fr)]">
      <Voice
        onEnded={onEnded}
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
        onSpoke={(index, words) =>
          setSpoken((now) =>
            now.index === index && now.words === words ? now : { index, words },
          )
        }
        shown={shown}
        onDraft={(words, countdown) => setDraftHeard({ words, countdown })}
      />

      <aside className="card flex min-h-0 flex-col p-4">
        <h2 className="border-b border-line pb-2 font-semibold">Conversation</h2>
        <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto py-3">
          {state.messages.map((m, i) => {
            if (m.sender !== "agent") {
              return (
                <p key={i} className={mine}>
                  {m.content}
                </p>
              );
            }
            const [said, unsaid] = split(m.content, i === count - 1 ? shown : Infinity);
            return (
              <p key={i} className={theirs}>
                {said}
                {/* Keeps the bubble at its full size, so nothing moves as words appear. */}
                <span className="invisible">{unsaid}</span>
              </p>
            );
          })}
          {words && !sending && (
            <div className="flex shrink-0 flex-col items-end gap-1" aria-live="polite">
              <p className={`${bubble} border border-dashed border-accent`}>{words}</p>
              <p className="text-xs text-muted">
                {countdown === null
                  ? "You can fix misheard words after the interview."
                  : `Sending in ${countdown}… keep speaking to add more`}
              </p>
            </div>
          )}
          {sending && <p className={`${mine} opacity-60`}>{sending}</p>}
          {sending && <p className="text-sm text-muted">The interviewer is replying…</p>}
          <div ref={end} />
        </div>

        <div className="space-y-3 empty:hidden">
          {error && (
            <p role="alert" className="alert text-sm">
              {error}
            </p>
          )}
          {note && <p className="note text-sm">{note}</p>}

          {state.input === "text" && typing && state.allow_typing && (
            <div className="flex items-end gap-2">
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
                className="field resize-none text-sm"
              />
              <button onClick={sendText} disabled={!!sending || !draft.trim()} className="btn">
                Send
              </button>
            </div>
          )}

          {state.input === "salary" && (
            <form onSubmit={sendSalary} onInput={noteTyping} className="space-y-3 text-sm">
              <SalaryInput name="current_ctc" label="Current salary, 0 if none" min={0} />
              <SalaryInput name="expected_ctc" label="Expected salary" min={0.01} />
              <button disabled={!!sending} className="btn">
                Send
              </button>
            </form>
          )}
        </div>
      </aside>
    </section>
  );
}
