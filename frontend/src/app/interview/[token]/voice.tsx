"use client";

import { useEffect, useRef, useState } from "react";

import { api } from "@/lib/api";

import { Meter } from "./meter";
import { type Frame, type Mic, openMic, play, RATE, toWav } from "./mic";
import type { State } from "./page";
import { spokenWords, split } from "./reveal";
import { Wave, type WaveState } from "./wave";

export type SpokenAnswer = {
  text: string;
  voice: {
    recordings: string[];
    speech_ms: number;
    transcribe_ms: number;
    talk_ms: number;
    pauses_ms: number[];
  };
};

type Props = {
  url: string;
  sessionKey: string;
  state: State;
  onState: (state: State) => void;
  /** An answer is on its way to the server. */
  sending: boolean;
  /** The candidate is typing instead, which HR has to allow. Questions are still read out. */
  typing: boolean;
  onTyping: (typing: boolean, note?: string) => void;
  /** True when the answer reached the server. */
  onSpoken: (answer: SpokenAnswer) => Promise<boolean>;
  onSkipUnclear: () => Promise<boolean>;
  /** Stayed silent even after the nudge. */
  onSilent: () => Promise<boolean>;
  /** The interviewer has finished speaking, or the candidate has started. */
  onListening: () => void;
  onSpeechStart: () => void;
  /** How many words of message `index` have been spoken so far. */
  onSpoke: (index: number, words: number) => void;
  /** How many words of the current message to show. */
  shown: number;
  /** What has been heard of the answer, for the conversation panel. */
  onDraft: (words: string, countdown: number | null) => void;
  /** The goodbye has been said: there is nothing more to hear. */
  onEnded: () => void;
};

type Phase = "thinking" | "speaking" | "listening";

// How long to wait after the candidate stops, in ms: [sounds finished, sounds unfinished].
const WAITS: Record<number, [number, number]> = {
  5: [1500, 4000],
  15: [2000, 6000],
  30: [3000, 8000],
};
const COUNTDOWN_MS = 2000; // the words stay this long, so there is time to add more
const THINK_MS = 10_000; // free thinking time, then the nudge and the timer
const THINK_LONG_MS = 20_000; // the same for the project question
const AFTER_NUDGE_MS = 10_000; // then move on
const NO_RUSH_MS = 60_000; // after the offer to stop
const LIMIT_MS = 180_000; // then move on at the next pause
const AMBER_MS = 150_000;
const NOISE_MS = 1200; // an unclear sound shorter than this is just a noise
const QUIET_MS = 800; // the detector reports the end of speech this long after it
const OVERLAP_MS = 400; // speech that began over the interviewer must go on this long into our turn
const LEAD_MS = 1000; // and this much of what came before the turn is kept

const LINES = {
  got_it: "Got it.",
  skip: "Sorry, I still couldn't catch that. Let's move on.",
  repeat: "Sorry, I didn't catch that. Could you say it again?",
  type_instead: "Sorry, I still couldn't catch that. Please type your answer instead.",
  nudge: "It's okay if you're not sure. Take a moment, or we can move on.",
  move_on: "No problem, let's move on.",
  wrap_up: "Thank you, let's pause there.",
};

const fresh = () => ({
  parts: [] as Float32Array[],
  texts: [] as string[],
  recordings: [] as string[],
  pending: 0, // stretches of speech still being turned into text
  speechMs: 0,
  transcribeMs: 0,
  talkMs: 0, // time spent speaking, pauses left out
  pausesMs: [] as number[], // the silences between stretches of speech
  startedAt: null as number | null,
  quietSince: 0,
  wordsAt: 0,
  finished: null as number | null, // Smart Turn's probability
  unclear: false, // something long could not be understood
  force: false, // Done was pressed
});

export function Voice(props: Props) {
  const { state, url, sessionKey, typing } = props;
  const [phase, setPhaseState] = useState<Phase>("thinking");
  const [hearing, setHearing] = useState(false); // sound that may be speech, right now
  const [micReady, setMicReady] = useState(false);
  const [micError, setMicError] = useState("");
  const [note, setNote] = useState("");
  const [words, setWords] = useState("");
  const [countdown, setCountdown] = useState<number | null>(null);
  const [elapsed, setElapsed] = useState<number | null>(null); // the answer timer
  const [spoke, setSpoke] = useState(false); // something was said in this answer
  const [failed, setFailed] = useState(false); // the answer did not reach the server
  const [offerSkip, setOfferSkip] = useState(false);
  const [loading, setLoading] = useState(false); // the question's audio is still being made

  const mic = useRef<Mic | null>(null);
  const bar = useRef<HTMLDivElement>(null);
  const loudness = useRef<number | null>(0); // of the interviewer's voice; null if not known
  const answer = useRef(fresh());
  const phaseRef = useRef<Phase>("thinking"); // the mic's answers count only when "listening"
  const turn = useRef(0); // goes up with each question, so that late work is dropped
  const talking = useRef(false);
  const beganEarly = useRef(false); // this stretch of speech started before our turn
  const soundAt = useRef(0); // when this stretch of speech started
  const openedAt = useRef(0);
  const listenSince = useRef(0);
  const warnedAt = useRef<number | null>(null);
  const failures = useRef(0);
  const acknowledged = useRef<Promise<void>>(Promise.resolve()); // the next question waits for it
  const stop = useRef<(() => void) | null>(null);
  const latest = useRef(props);
  useEffect(() => {
    latest.current = props;
  });

  const headers = { "X-Session-Key": sessionKey };

  function setPhase(next: Phase) {
    phaseRef.current = next;
    setPhaseState(next);
  }

  function clearAnswer() {
    answer.current = fresh();
    listenSince.current = performance.now();
    setWords("");
    setCountdown(null);
    setElapsed(null);
    setSpoke(false);
    setFailed(false);
    warnedAt.current = null;
  }

  /** Plays a line and resolves when it ends or is skipped. `show` marks the screen "Speaking". */
  function say(path: string, text: string, show = true, follow?: (frame: Frame | null) => void) {
    stop.current?.();
    return new Promise<void>((resolve) => {
      const done = () => {
        stop.current = null;
        loudness.current = 0;
        resolve();
      };
      const started = () => {
        setLoading(false);
        if (show) setPhase("speaking");
      };
      const frame = (next: Frame | null) => {
        loudness.current = next && next.level;
        follow?.(next);
      };
      const cut = play(`${url}/voice/${path}`, sessionKey, text, started, done, frame);
      stop.current = () => {
        cut();
        done();
      };
    });
  }

  const sayLine = (name: keyof typeof LINES, show = true) =>
    say(`lines/${name}`, LINES[name], show);

  function startListening() {
    openedAt.current = listenSince.current = performance.now();
    warnedAt.current = null;
    setPhase("listening");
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
    const stretch = current.parts.length;

    const post = <T,>(path: string, body: Blob) =>
      api<T>(`${url}/voice/${path}`, {
        method: "POST",
        headers: { ...headers, "Content-Type": "audio/wav" },
        body,
      });

    // Smart Turn hears the end of the whole answer, not only the last stretch.
    void post<{ probability: number | null }>("turn", toWav(current.parts.slice(-6)))
      .then((result) => {
        if (stretch === current.parts.length) current.finished = result.probability;
      })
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
        setNote("");
      } else if (ms >= NOISE_MS) {
        current.unclear = true;
      }
    } catch {
      if (answer.current !== current) return;
      if (latest.current.state.allow_typing) {
        latest.current.onTyping(true, "Speech to text is not working. Please type your answer.");
      } else {
        setNote("That did not come through. Please say it again, or contact HR if this continues.");
      }
    } finally {
      current.transcribeMs += performance.now() - started;
      current.pending -= 1;
    }
  }

  async function submit(text: string, wrapUp: boolean) {
    const current = answer.current;
    const asked = turn.current;
    setPhase("thinking");
    setCountdown(null);
    setFailed(false);
    // Said at once, while the next question is prepared.
    acknowledged.current = wrapUp ? sayLine("wrap_up") : sayLine("got_it", false);
    const sent = await latest.current.onSpoken({
      text: text.slice(0, 4000),
      voice: {
        recordings: current.recordings.slice(-20),
        speech_ms: Math.round(current.speechMs),
        transcribe_ms: Math.round(current.transcribeMs),
        talk_ms: Math.round(current.talkMs),
        pauses_ms: current.pausesMs.slice(-100),
      },
    });
    if (sent || turn.current !== asked) return; // the next question takes over
    await acknowledged.current;
    if (turn.current !== asked) return;
    current.force = false;
    setFailed(true);
    setPhase("listening");
  }

  /** Twice not understood, and typing is not allowed: move on without a score. */
  async function skipUnclear() {
    const asked = turn.current;
    setPhase("thinking");
    acknowledged.current = sayLine("skip");
    const sent = await latest.current.onSkipUnclear();
    if (!sent && turn.current === asked) startListening();
  }

  /** "It's okay if you're not sure": from here the answer timer runs. */
  async function nudge() {
    const asked = turn.current;
    setPhase("thinking");
    await sayLine("nudge");
    if (turn.current !== asked) return;
    openedAt.current = warnedAt.current = performance.now();
    setPhase("listening");
  }

  async function moveOn() {
    const asked = turn.current;
    setPhase("thinking");
    // After the last question there is nothing to move on to: the goodbye follows.
    const { closing, no_rush } = latest.current.state;
    acknowledged.current = closing || no_rush ? Promise.resolve() : sayLine("move_on");
    const sent = await latest.current.onSilent();
    if (!sent && turn.current === asked) startListening();
  }

  async function askToRepeat() {
    const asked = turn.current;
    setPhase("thinking");
    await sayLine("repeat");
    if (turn.current === asked) startListening();
  }

  async function askToType() {
    const asked = turn.current;
    setOfferSkip(true);
    setPhase("thinking");
    await sayLine("type_instead");
    if (turn.current !== asked) return;
    startListening();
    latest.current.onTyping(true);
  }

  /** Runs a few times a second and decides what the silence means. */
  function tick() {
    const { state, typing, sending } = latest.current;
    const current = answer.current;
    const now = performance.now();
    if (phaseRef.current !== "listening" || sending || failed) return;
    if (typing || state.input !== "text" || !mic.current) return;

    if (current.startedAt === null) {
      if (talking.current) return;
      if (warnedAt.current !== null) {
        setElapsed(now - warnedAt.current);
        if (now - warnedAt.current > AFTER_NUDGE_MS) void moveOn();
        return;
      }
      const free = state.think_seconds >= 30 ? THINK_LONG_MS : THINK_MS;
      if (now - listenSince.current > (state.no_rush ? NO_RUSH_MS : free)) {
        if (state.closing || state.no_rush) void moveOn();
        else void nudge();
      }
      return;
    }

    const length = now - current.startedAt;
    setElapsed(length);
    setSpoke(true);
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
      if (failures.current === 1) void askToRepeat();
      else if (state.allow_typing) void askToType();
      else void skipUnclear();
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

  const answering = () => {
    const { state, typing, sending } = latest.current;
    return phaseRef.current === "listening" && !sending && !typing && state.input === "text";
  };

  function quiet() {
    talking.current = false;
    setHearing(false);
  }

  useEffect(() => {
    let closed = false;
    const turns = turn;
    if (latest.current.state.step === "closed") return;
    openMic({
      onSound: () => {
        talking.current = true;
        soundAt.current = performance.now();
        beganEarly.current = phaseRef.current !== "listening";
        setHearing(true);
        setCountdown(null); // the first sound stops the countdown
      },
      onStart: () => {
        if (!answering()) return;
        // The timer may already be running after the nudge.
        answer.current.startedAt ??= warnedAt.current ?? performance.now();
        latest.current.onSpeechStart();
      },
      onNoise: () => {
        quiet();
        answer.current.wordsAt = performance.now(); // the countdown starts again
      },
      onEnd: (samples) => {
        quiet();
        if (!answering()) return;
        const now = performance.now();
        const ours = now - openedAt.current;
        if (beganEarly.current) {
          // It began over the interviewer. Keep the part that belongs to this turn.
          if (ours < QUIET_MS + OVERLAP_MS) return;
          samples = samples.slice(-Math.ceil(((ours + LEAD_MS) / 1000) * RATE));
        }
        const current = answer.current;
        current.startedAt ??= warnedAt.current ?? now - (samples.length / RATE) * 1000;
        // Timed for HR's view of how the answer was delivered. Done cuts the quiet short.
        const began = Math.max(soundAt.current, openedAt.current);
        current.talkMs += Math.max(0, now - (current.force ? 0 : QUIET_MS) - began);
        if (current.parts.length) {
          const pause = Math.round(began - current.quietSince);
          if (pause > 0) current.pausesMs.push(pause);
        }
        void heard(samples);
      },
      onLevel: (level) => {
        if (bar.current) bar.current.style.transform = `scaleX(${level})`;
      },
    })
      .then((opened) => {
        if (closed) return opened.destroy();
        mic.current = opened;
        setMicReady(true);
        listenSince.current = performance.now();
      })
      .catch(() => {
        setMicError("The microphone could not be opened.");
        if (latest.current.state.allow_typing) latest.current.onTyping(true);
      });
    const timer = setInterval(() => tickRef.current(), 100);
    return () => {
      closed = true;
      turns.current += 1;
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
    const asked = ++turn.current;
    clearAnswer();
    failures.current = 0;
    setOfferSkip(false);
    setNote("");
    setPhase("thinking");
    void (async () => {
      await acknowledged.current;
      if (turn.current !== asked) return;
      setLoading(true);
      await say(`speech/${count - 1}`, last.content, true, (frame) =>
        latest.current.onSpoke(
          count - 1,
          frame ? spokenWords(last.content, frame) : Number.MAX_SAFE_INTEGER,
        ),
      );
      // Finished, skipped or never played: the whole text is there to read.
      latest.current.onSpoke(count - 1, Number.MAX_SAFE_INTEGER);
      if (turn.current !== asked) return;
      setLoading(false);
      startListening();
      if (latest.current.state.step === "closed") {
        mic.current?.destroy();
        mic.current = null; // closing it twice is an error
        latest.current.onEnded();
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [count]);

  function doneSpeaking() {
    answer.current.force = true;
    if (talking.current) {
      mic.current?.flush();
    }
  }

  const closed = state.step === "closed";
  const thinking = phase === "thinking" || props.sending;
  const listening = !thinking && phase === "listening";
  const open = listening && !closed && !typing && state.input === "text" && !micError;
  const started = spoke;
  const speaking = !thinking && phase === "speaking";
  const status = speaking
    ? "Speaking"
    : closed && !thinking
      ? "Interview ended"
      : micError
        ? "Microphone not available"
        : thinking
          ? "Thinking…"
          : typing
            ? "Your turn: type your answer"
            : state.input === "salary"
              ? "Your turn: fill in the boxes on the right"
              : !micReady
                ? "Starting your microphone…"
                : hearing
                  ? "Hearing you"
                  : started
                    ? "Got it"
                    : "Your turn";
  const wave: WaveState = speaking
    ? "speaking"
    : thinking
      ? "thinking"
      : closed
        ? "idle"
        : "listening";

  const draft = open ? words : "";
  const sendingIn = open ? countdown : null;
  useEffect(() => {
    latest.current.onDraft(draft, sendingIn);
  }, [draft, sendingIn]);

  const question = [...state.messages].reverse().find((m) => m.sender === "agent")?.content ?? "";
  const [said, unsaid] = split(question, props.shown);

  // A long question scrolls along with the voice.
  const box = useRef<HTMLDivElement>(null);
  const reached = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    const list = box.current;
    const mark = reached.current;
    if (list && mark) list.scrollTop = mark.offsetTop - list.clientHeight + 48;
  }, [props.shown]);

  return (
    <div className="card flex min-h-0 flex-col items-center gap-3 p-4">
      <div className="flex w-full items-start justify-between gap-4">
        <span className="text-sm font-medium text-muted">AI Interviewer · {state.role}</span>
        {!closed && (
          <div className="w-36 shrink-0 rounded-xl border border-line bg-pill px-3 py-2 text-xs font-medium">
            You ({micError ? "No mic" : micReady ? "Mic On" : "Starting…"})
            <Meter bar={bar} active={hearing} />
          </div>
        )}
      </div>

      {micError && !closed && (
        <p role="alert" className="alert w-full max-w-lg text-sm">
          {micError}{" "}
          {state.allow_typing
            ? "You can type your answers."
            : "Allow it in the address bar and reload the page, or contact HR."}
        </p>
      )}

      <div className="relative shrink-0">
        <div
          aria-hidden="true"
          className="absolute inset-0 rounded-full opacity-40 blur-2xl"
          style={{ background: "radial-gradient(circle at 35% 35%, #5eead4, #008060)" }}
        />
        <div className="relative">
          <Wave state={wave} level={loudness} />
        </div>
      </div>
      <p className="text-lg font-semibold" aria-live="polite">
        {status}
      </p>
      <div className="flex min-h-24 w-full max-w-2xl flex-1 flex-col items-center">
        {question && (
          // The rounded box itself scrolls, so a long question keeps its corners.
          <div
            ref={box}
            className="relative max-h-full w-full overflow-y-auto rounded-3xl bg-pill px-5 py-3"
          >
            <p className="text-center whitespace-pre-wrap">
              {said}
              <span ref={reached} />
              {/* Takes its place already, so the text does not move as it appears. */}
              <span className="invisible">{unsaid}</span>
            </p>
          </div>
        )}
        {!closed && !unsaid && state.answer_time && (
          <p className="mt-2 text-sm text-muted">
            Suggested answer: {state.answer_time}. Only a guide.
          </p>
        )}
      </div>
      {note && <p className="note text-sm">{note}</p>}

      <div className="flex min-h-14 flex-wrap items-center justify-center gap-3 rounded-full border border-line bg-card px-4 py-2 shadow-sm empty:hidden">
        {speaking && (
          <button onClick={() => stop.current?.()} className="btn-plain">
            Skip
          </button>
        )}
        {!closed && thinking && loading && !props.sending && (
          <button onClick={() => stop.current?.()} className="btn-plain">
            Answer now
          </button>
        )}
        {open && started && (
          <button onClick={doneSpeaking} className="btn">
            Done speaking
          </button>
        )}
        {!closed && failed && (
          <button onClick={() => void submit(words, false)} className="btn">
            Send again
          </button>
        )}
        {!closed && state.allow_typing && state.input === "text" && !micError && (
          <button
            onClick={() => {
              clearAnswer();
              props.onTyping(!typing);
              startListening();
            }}
            className="btn-plain"
          >
            {typing ? "Speak instead" : "Type instead"}
          </button>
        )}
        {!closed && state.allow_typing && offerSkip && state.input === "text" && (
          <button onClick={() => void props.onSkipUnclear()} className="btn-plain">
            Skip this question
          </button>
        )}
        {open && <Ring remaining={elapsed === null ? LIMIT_MS : Math.max(0, LIMIT_MS - elapsed)} />}
      </div>
    </div>
  );
}

/** Time left for one answer: plain, then amber, then red and pulsing. */
function Ring({ remaining }: { remaining: number }) {
  const length = 2 * Math.PI * 16;
  const used = LIMIT_MS - remaining;
  const colour =
    remaining === 0 ? "text-danger" : used >= AMBER_MS ? "text-warn" : "text-muted";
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
