"use client";

import { useEffect, useRef, useState } from "react";

import { api } from "@/lib/api";

import { type Mic, openMic, play, RATE, toWav } from "./mic";
import type { State } from "./page";

export type SpokenAnswer = {
  text: string;
  voice: { recordings: string[]; speech_ms: number; transcribe_ms: number };
};

type Props = {
  url: string;
  sessionKey: string;
  state: State;
  onState: (state: State) => void;
  /** The candidate is typing instead. Questions are still read out. */
  typing: boolean;
  onTyping: (typing: boolean, note?: string) => void;
  /** True when the answer reached the server. */
  onSpoken: (answer: SpokenAnswer) => Promise<boolean>;
  onSkipUnclear: () => void;
  /** The interviewer has finished speaking, or the candidate has started. */
  onListening: () => void;
  onSpeechStart: () => void;
};

// How long to wait after the candidate stops, in ms: [sounds finished, sounds unfinished].
const WAITS: Record<number, [number, number]> = {
  5: [1500, 4000],
  15: [2000, 6000],
  30: [3000, 8000],
};
const COUNTDOWN_MS = 3000; // always this long to see the words before they are sent
const CHECK_IN_MS = 20_000;
const CHECK_IN_TECHNICAL_MS = 40_000;
const END_WARNING_MS = 30_000;
const LIMIT_MS = 180_000; // then move on at the next pause
const AMBER_MS = 150_000;
const NOISE_MS = 1200; // an unclear sound shorter than this is just a noise
const QUIET_MS = 800; // the detector reports the end of speech this long after it

const LINES = {
  repeat: "Sorry, I didn't catch that. Could you say it again?",
  type_instead: "Sorry, I still couldn't catch that. Please type your answer instead.",
  check_in: "Are you still there? Take your time, but the interview will end soon if I hear nothing.",
  wrap_up: "Thank you, let's pause there.",
};

const fresh = () => ({
  parts: [] as Float32Array[],
  texts: [] as string[],
  recordings: [] as string[],
  pending: 0, // stretches of speech still being turned into text
  speechMs: 0,
  transcribeMs: 0,
  startedAt: null as number | null,
  quietSince: 0,
  wordsAt: 0,
  finished: null as number | null, // Smart Turn's probability
  unclear: false, // something long could not be understood
  force: false, // Done was pressed
});

export function Voice(props: Props) {
  const { state, url, sessionKey, typing } = props;
  const [speaking, setSpeaking] = useState(false);
  const [micError, setMicError] = useState("");
  const [words, setWords] = useState("");
  const [countdown, setCountdown] = useState<number | null>(null);
  const [ending, setEnding] = useState<number | null>(null);
  const [elapsed, setElapsed] = useState<number | null>(null);
  const [failed, setFailed] = useState(false); // the answer did not reach the server
  const [offerSkip, setOfferSkip] = useState(false);

  const mic = useRef<Mic | null>(null);
  const answer = useRef(fresh());
  const talking = useRef(false);
  const busy = useRef(false); // speaking or sending: the mic is ignored
  const stop = useRef<(() => void) | null>(null);
  const listenSince = useRef(0);
  const warnedAt = useRef<number | null>(null);
  const failures = useRef(0);
  const latest = useRef(props);
  useEffect(() => {
    latest.current = props;
  });

  const headers = { "X-Session-Key": sessionKey };

  function clearAnswer() {
    answer.current = fresh();
    talking.current = false;
    listenSince.current = performance.now();
    setWords("");
    setCountdown(null);
    setElapsed(null);
    setFailed(false);
  }

  function say(path: string, text: string, then?: () => void) {
    stop.current?.();
    busy.current = true;
    setSpeaking(true);
    const done = () => {
      stop.current = null;
      busy.current = false;
      setSpeaking(false);
      then?.();
    };
    const cut = play(`${url}/voice/${path}`, sessionKey, text, done);
    stop.current = () => {
      cut();
      done();
    };
  }

  const sayLine = (name: keyof typeof LINES, then?: () => void) =>
    say(`lines/${name}`, LINES[name], then);

  function startListening() {
    listenSince.current = performance.now();
    warnedAt.current = null;
    setEnding(null);
    latest.current.onListening();
  }

  async function heard(samples: Float32Array) {
    const current = answer.current;
    const ms = (samples.length / RATE) * 1000;
    current.parts.push(samples);
    current.speechMs += ms;
    current.quietSince = performance.now() - QUIET_MS;
    current.finished = null;
    current.pending += 1;

    const post = <T,>(path: string, body: Blob) =>
      api<T>(`${url}/voice/${path}`, {
        method: "POST",
        headers: { ...headers, "Content-Type": "audio/wav" },
        body,
      });

    // Smart Turn hears the end of the whole answer, not only the last stretch.
    void post<{ probability: number | null }>("turn", toWav(current.parts.slice(-6)))
      .then((turn) => (current.finished = turn.probability))
      .catch(() => {});

    const index = current.texts.push("") - 1;
    const wav = toWav([samples]);
    const started = performance.now();
    type Heard = { text: string; unclear: boolean; recording: string | null };
    try {
      const result = await post<Heard>("transcribe", wav).catch(() => post<Heard>("transcribe", wav));
      if (answer.current !== current) return;
      if (result.recording) current.recordings.push(result.recording);
      if (!result.unclear) {
        current.texts[index] = result.text;
        current.wordsAt = performance.now();
        setWords(current.texts.filter(Boolean).join(" "));
      } else if (ms >= NOISE_MS) {
        current.unclear = true;
      }
    } catch {
      if (answer.current === current) {
        latest.current.onTyping(true, "Speech to text is not working. Please type your answer.");
      }
    } finally {
      current.transcribeMs += performance.now() - started;
      current.pending -= 1;
    }
  }

  async function submit(text: string, wrapUp: boolean) {
    const current = answer.current;
    busy.current = true;
    setCountdown(null);
    setFailed(false);
    if (wrapUp) await new Promise<void>((resolve) => sayLine("wrap_up", resolve));
    busy.current = true;
    const sent = await latest.current.onSpoken({
      text: text.slice(0, 4000),
      voice: {
        recordings: current.recordings.slice(-20),
        speech_ms: Math.round(current.speechMs),
        transcribe_ms: Math.round(current.transcribeMs),
      },
    });
    if (answer.current !== current) return; // the next question has already arrived
    busy.current = false;
    if (sent) clearAnswer();
    else {
      current.force = false;
      setFailed(true);
    }
  }

  /** Runs a few times a second and decides what the silence means. */
  function tick() {
    const { state, typing } = latest.current;
    const current = answer.current;
    const now = performance.now();
    if (busy.current || typing || state.input !== "text" || !mic.current || failed) return;

    if (current.startedAt === null) {
      if (talking.current) return;
      if (warnedAt.current === null) {
        const patience = state.think_seconds >= 30 ? CHECK_IN_TECHNICAL_MS : CHECK_IN_MS;
        if (now - listenSince.current > patience) {
          sayLine("check_in", () => (warnedAt.current = performance.now()));
        }
        return;
      }
      const left = END_WARNING_MS - (now - warnedAt.current);
      setEnding(Math.max(0, Math.ceil(left / 1000)));
      if (left <= 0) {
        busy.current = true;
        api<State>(`${url}/voice/no-response`, { method: "POST", headers })
          .then(latest.current.onState)
          .catch(() => (busy.current = false));
      }
      return;
    }

    const length = now - current.startedAt;
    setElapsed(length);
    if (talking.current || current.pending > 0) return;

    const text = current.texts.filter(Boolean).join(" ");
    const quiet = now - current.quietSince;
    const [done, notDone] = WAITS[state.think_seconds] ?? WAITS[15];

    if (!text) {
      if (quiet < notDone && !current.force) return;
      const unclear = current.unclear;
      clearAnswer();
      if (!unclear) return; // a noise
      failures.current += 1;
      if (failures.current === 1) sayLine("repeat", startListening);
      else {
        setOfferSkip(true);
        sayLine("type_instead", () => latest.current.onTyping(true));
      }
      return;
    }

    // A short answer to an open question probably has more coming.
    const extra = state.think_seconds >= 15 && text.split(" ").length < 8 ? 1000 : 0;
    const wait = (current.finished !== null && current.finished >= 0.5 ? done : notDone) + extra;
    const send = Math.max(current.quietSince + wait, current.wordsAt + COUNTDOWN_MS);
    const left = send - now;
    const overtime = length >= LIMIT_MS;
    setCountdown(left <= COUNTDOWN_MS && left > 0 ? Math.ceil(left / 1000) : null);
    if (left <= 0 || current.force || overtime) void submit(text, overtime);
  }

  const tickRef = useRef(tick);
  useEffect(() => {
    tickRef.current = tick;
  });

  useEffect(() => {
    let closed = false;
    if (latest.current.state.step === "closed") return;
    openMic({
      onStart: () => {
        const { state, typing } = latest.current;
        if (busy.current || typing || state.input !== "text") return;
        talking.current = true;
        answer.current.startedAt ??= performance.now();
        warnedAt.current = null;
        setEnding(null);
        setCountdown(null);
        latest.current.onSpeechStart();
      },
      onEnd: (samples) => {
        if (!talking.current) return; // it began while the interviewer was speaking
        talking.current = false;
        if (!busy.current && !latest.current.typing) void heard(samples);
      },
    })
      .then((opened) => {
        if (closed) return opened.destroy();
        mic.current = opened;
        startListening();
      })
      .catch(() => {
        setMicError("The microphone could not be opened.");
        latest.current.onTyping(true);
      });
    const timer = setInterval(() => tickRef.current(), 200);
    return () => {
      closed = true;
      clearInterval(timer);
      stop.current?.();
      mic.current?.destroy();
      mic.current = null;
    };
    // Opens once; everything that changes is read through refs.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // A new question: read it out, then listen.
  const count = state.messages.length;
  useEffect(() => {
    const last = latest.current.state.messages[count - 1];
    if (!last || last.sender !== "agent") return;
    clearAnswer();
    failures.current = 0;
    setOfferSkip(false);
    say(`speech/${count - 1}`, last.content, () => {
      startListening();
      if (latest.current.state.step === "closed") mic.current?.destroy();
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [count]);

  function doneSpeaking() {
    answer.current.force = true;
    if (talking.current) {
      mic.current?.flush();
    }
  }

  if (state.step === "closed") {
    return speaking ? (
      <button onClick={() => stop.current?.()} className="mt-4 underline">
        Skip
      </button>
    ) : null;
  }

  const listening = !speaking && !typing && state.input === "text" && !micError;
  const remaining = elapsed === null ? null : Math.max(0, LIMIT_MS - elapsed);

  return (
    <div className="mt-4 space-y-3">
      {micError && <p className="text-sm text-red-700">{micError}</p>}
      <div className="flex items-center gap-4">
        <p className="font-semibold" aria-live="polite">
          {speaking ? "Interviewer speaking" : listening ? "Listening" : ""}
        </p>
        {speaking && (
          <button onClick={() => stop.current?.()} className="underline">
            Skip
          </button>
        )}
        {listening && remaining !== null && <Ring remaining={remaining} />}
      </div>

      {listening && words && (
        <p className="ml-auto w-fit max-w-[85%] rounded-lg border border-zinc-300 px-4 py-2">
          {words}
        </p>
      )}
      {listening && countdown !== null && (
        <p className="text-right text-sm text-zinc-500">Sending in {countdown}…</p>
      )}
      {listening && ending !== null && (
        <p role="alert" className="rounded border border-amber-300 bg-amber-50 p-3">
          I can&apos;t hear you. The interview will end in {ending} s unless you speak or type.
        </p>
      )}

      <div className="flex items-center gap-4">
        {listening && elapsed !== null && (
          <button onClick={doneSpeaking} className="rounded bg-zinc-900 px-4 py-2 text-white">
            Done speaking
          </button>
        )}
        {failed && (
          <button onClick={() => void submit(words, false)} className="rounded border px-4 py-2">
            Send again
          </button>
        )}
        {state.input === "text" && !micError && (
          <button
            onClick={() => {
              clearAnswer();
              props.onTyping(!typing);
              startListening();
            }}
            className="text-sm underline"
          >
            {typing ? "Speak instead" : "Type instead"}
          </button>
        )}
        {offerSkip && state.input === "text" && (
          <button onClick={props.onSkipUnclear} className="text-sm underline">
            Skip this question
          </button>
        )}
      </div>
    </div>
  );
}

/** Time left for one answer: plain, then amber, then red and pulsing. */
function Ring({ remaining }: { remaining: number }) {
  const length = 2 * Math.PI * 16;
  const used = LIMIT_MS - remaining;
  const colour =
    remaining === 0 ? "text-red-600" : used >= AMBER_MS ? "text-amber-500" : "text-zinc-400";
  const seconds = Math.ceil(remaining / 1000);
  return (
    <div className={`flex items-center gap-2 ${colour} ${remaining === 0 ? "animate-pulse" : ""}`}>
      <svg viewBox="0 0 40 40" className="h-8 w-8 -rotate-90" aria-hidden="true">
        <circle cx="20" cy="20" r="16" fill="none" stroke="currentColor" strokeWidth="4" opacity="0.2" />
        <circle
          cx="20"
          cy="20"
          r="16"
          fill="none"
          stroke="currentColor"
          strokeWidth="4"
          strokeDasharray={length}
          strokeDashoffset={remaining === 0 ? 0 : length * (used / LIMIT_MS)}
        />
      </svg>
      <span className="text-sm tabular-nums">
        {remaining === 0
          ? "Wrap up"
          : `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`}
      </span>
    </div>
  );
}
