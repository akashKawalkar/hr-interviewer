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

/** Plays the server's recording of a line. Returns a function that cuts it off. */
export function play(
  url: string,
  sessionKey: string,
  fallbackText: string,
  started: () => void, // sound is actually coming out
  done: () => void,
): () => void {
  let stopped = false;
  let audio: HTMLAudioElement | null = null;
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
    return { blob: await response.blob(), parts: Number(response.headers.get("X-Parts") ?? 1) };
  };

  // False when the browser refuses to play, as it can before the page has been clicked.
  const playOne = (blob: Blob) =>
    new Promise<boolean>((resolve) => {
      const source = URL.createObjectURL(blob);
      const ended = (played: boolean) => {
        URL.revokeObjectURL(source);
        resolve(played);
      };
      audio = new Audio(source);
      audio.onplaying = started;
      audio.onended = () => ended(true);
      audio.onerror = () => ended(false);
      audio.play().catch(() => ended(false));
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
        if (!(await playOne(current.blob)) || !more) break;
        current = await next;
        part += 1;
      }
      finish();
    } catch {
      // Our voice is not available: the browser reads it, unless part was already heard.
      if (stopped) return;
      if (part === 0) browserVoice(fallbackText, started, finish);
      else finish();
    }
  })();

  return () => {
    stopped = true;
    audio?.pause();
    if ("speechSynthesis" in window) speechSynthesis.cancel();
  };
}
