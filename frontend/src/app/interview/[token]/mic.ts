/** The microphone, the recording format and the interviewer's voice. */

export const RATE = 16000; // what the speech detector gives us

/** flush hands over speech still in progress, then carries on listening. */
export type Mic = { flush: () => void; destroy: () => void };

type Listener = {
  onSound?: () => void; // the first sound that may be speech
  onStart: () => void; // real speech, not a short noise
  onNoise?: () => void; // it was only a short noise
  onEnd: (audio: Float32Array) => void;
  onLevel?: (level: number) => void; // loudness from 0 to 1, about 30 times a second
};

const level = (frame: Float32Array) => {
  const power = frame.reduce((total, sample) => total + sample * sample, 0) / frame.length;
  return Math.min(1, Math.sqrt(Math.sqrt(power)) * 2.2);
};

/** Opens the mic and calls back for each stretch of speech. Throws if the mic cannot be used. */
export async function openMic(listener: Listener): Promise<Mic> {
  const { MicVAD } = await import("@ricky0123/vad-web");
  const vad = await MicVAD.new({
    model: "v5",
    baseAssetPath: "/vad/",
    onnxWASMBasePath: "/vad/",
    positiveSpeechThreshold: 0.5,
    negativeSpeechThreshold: 0.35,
    redemptionMs: 800, // this much quiet ends a stretch of speech
    preSpeechPadMs: 300,
    minSpeechMs: 250,
    submitUserSpeechOnPause: true,
    startOnLoad: true,
    // The mic stays open while paused, so it restarts at once.
    pauseStream: async () => {},
    resumeStream: async (stream) => stream,
    onSpeechStart: () => listener.onSound?.(),
    onSpeechRealStart: listener.onStart,
    onVADMisfire: () => listener.onNoise?.(),
    onSpeechEnd: listener.onEnd,
    onFrameProcessed: (_, frame) => listener.onLevel?.(level(frame)),
  });
  let stream: MediaStream | null = null;
  return {
    flush: () => void vad.pause().then(() => vad.start()),
    destroy: () => {
      stream = (vad as unknown as { _stream?: MediaStream })._stream ?? stream;
      stream?.getTracks().forEach((track) => track.stop());
      void vad.destroy();
    },
  };
}

/** 16 kHz mono 16-bit WAV. */
export function toWav(parts: Float32Array[]): Blob {
  const length = parts.reduce((total, part) => total + part.length, 0);
  const view = new DataView(new ArrayBuffer(44 + length * 2));
  const text = (at: number, value: string) =>
    [...value].forEach((c, i) => view.setUint8(at + i, c.charCodeAt(0)));
  text(0, "RIFF");
  view.setUint32(4, 36 + length * 2, true);
  text(8, "WAVE");
  text(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true); // PCM
  view.setUint16(22, 1, true); // mono
  view.setUint32(24, RATE, true);
  view.setUint32(28, RATE * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  text(36, "data");
  view.setUint32(40, length * 2, true);
  let at = 44;
  for (const part of parts) {
    for (const sample of part) {
      view.setInt16(at, Math.max(-1, Math.min(1, sample)) * 32767, true);
      at += 2;
    }
  }
  return new Blob([view], { type: "audio/wav" });
}

/** Reads the text with the browser's own voice, when ours is not available. */
function browserVoice(text: string, started: () => void, done: () => void) {
  if (!("speechSynthesis" in window)) return done();
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.onstart = started;
  const voices = speechSynthesis.getVoices().filter((v) => v.lang === "en-US");
  utterance.voice =
    voices.find((v) => /aria|jenny|zira|samantha|female/i.test(v.name)) ?? voices[0] ?? null;
  utterance.lang = "en-US";
  utterance.onend = done;
  utterance.onerror = done;
  speechSynthesis.speak(utterance);
}

/** Where the voice has got to: the words of the piece being played, and how far into it. */
export type Frame = { level: number; before: number; count: number; fraction: number };

const STEP = 0.03; // seconds of sound for each loudness value

/** Loudness over time, worked out from the file, so playback itself is left alone. */
async function loudness(blob: Blob): Promise<number[]> {
  try {
    const context = new OfflineAudioContext(1, 1, 44100);
    const sound = await context.decodeAudioData(await blob.arrayBuffer());
    const samples = sound.getChannelData(0);
    const size = Math.round(sound.sampleRate * STEP);
    const values: number[] = [];
    for (let at = 0; at < samples.length; at += size) {
      values.push(level(samples.subarray(at, at + size)));
    }
    return values;
  } catch {
    return [];
  }
}

/** Plays the server's recording of a line. Returns a function that cuts it off. */
export function play(
  url: string,
  sessionKey: string,
  fallbackText: string,
  started: () => void, // sound is actually coming out
  done: () => void,
  onFrame: (frame: Frame | null) => void, // null: the timing is not known
): () => void {
  let stopped = false;
  let audio: HTMLAudioElement | null = null;
  let drawing = 0;
  const finish = () => {
    if (stopped) return;
    stopped = true;
    done();
  };

  // A long message comes one sentence at a time.
  const load = async (part: number) => {
    const response = await fetch(`${url}?part=${part}`, {
      headers: { "X-Session-Key": sessionKey },
    });
    if (!response.ok) throw new Error("no voice");
    const header = (name: string, otherwise: number) =>
      Number(response.headers.get(name) ?? otherwise);
    const blob = await response.blob();
    return {
      blob,
      levels: await loudness(blob),
      parts: header("X-Parts", 1),
      before: header("X-Words-Before", 0),
      count: header("X-Words", 0),
    };
  };

  // False when the browser refuses to play, as it can before the page has been clicked.
  const playOne = ({ blob, levels, before, count }: Awaited<ReturnType<typeof load>>) =>
    new Promise<boolean>((resolve) => {
      const source = URL.createObjectURL(blob);
      const ended = (played: boolean) => {
        cancelAnimationFrame(drawing);
        URL.revokeObjectURL(source);
        resolve(played);
      };
      const player = (audio = new Audio(source));
      const follow = () => {
        if (stopped || player.paused) return;
        // An older server does not say which words these are: then show the whole text.
        onFrame(
          count
            ? {
                level: levels[Math.floor(player.currentTime / STEP)] ?? 0,
                before,
                count,
                fraction: player.duration ? player.currentTime / player.duration : 0,
              }
            : null,
        );
        drawing = requestAnimationFrame(follow);
      };
      player.onplaying = () => {
        started();
        cancelAnimationFrame(drawing);
        follow();
      };
      player.onended = () => ended(true);
      player.onerror = () => ended(false);
      player.play().catch(() => ended(false));
    });

  (async () => {
    let next = load(0);
    let part = 0;
    try {
      let current = await next;
      for (;;) {
        if (stopped) return;
        const more = part + 1 < current.parts;
        if (more) {
          next = load(part + 1); // made while this sentence plays
          next.catch(() => {});
        }
        if (!(await playOne(current)) || !more) break;
        current = await next;
        part += 1;
      }
      finish();
    } catch {
      // Our voice is not available: the browser reads it, unless part was already heard.
      if (stopped) return;
      if (part === 0) {
        onFrame(null);
        browserVoice(fallbackText, started, finish);
      } else finish();
    }
  })();

  return () => {
    stopped = true;
    cancelAnimationFrame(drawing);
    audio?.pause();
    if ("speechSynthesis" in window) speechSynthesis.cancel();
  };
}
