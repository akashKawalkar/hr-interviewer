"use client";

import { useEffect, useRef, useState } from "react";

import { api, errorText } from "@/lib/api";

const MAX_WIDTH = 640;

type Result = { tips: string[]; retakes_left: number };

/** Turns the camera on, takes one photo, sends it and turns the camera off. */
export function PhotoCheck({
  url,
  taken,
  onTaken,
}: {
  url: string;
  taken: boolean; // already sent, for example before a refresh
  onTaken: () => void;
}) {
  const [step, setStep] = useState<"off" | "on" | "sending" | "done">(taken ? "done" : "off");
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState("");
  const [showing, setShowing] = useState(false); // the camera has sent its first picture
  const video = useRef<HTMLVideoElement>(null);
  const stream = useRef<MediaStream | null>(null);
  const gone = useRef(false);

  function cameraOff() {
    stream.current?.getTracks().forEach((track) => track.stop());
    stream.current = null;
  }

  useEffect(() => {
    gone.current = false;
    return () => {
      gone.current = true;
      cameraOff();
    };
  }, []);

  // The video element appears only once the camera is on.
  useEffect(() => {
    if (step === "on" && video.current) video.current.srcObject = stream.current;
  }, [step]);

  async function turnOn() {
    setError("");
    try {
      const opened = await navigator.mediaDevices.getUserMedia({
        video: { width: MAX_WIDTH, facingMode: "user" },
      });
      if (gone.current) return opened.getTracks().forEach((track) => track.stop());
      stream.current = opened;
      setShowing(false);
      setStep("on");
    } catch {
      setError("The camera could not be opened. Allow it in the address bar, or contact HR.");
    }
  }

  async function take() {
    const source = video.current;
    if (!source?.videoWidth) return;
    const scale = Math.min(1, MAX_WIDTH / source.videoWidth);
    const canvas = document.createElement("canvas");
    canvas.width = source.videoWidth * scale;
    canvas.height = source.videoHeight * scale;
    canvas.getContext("2d")?.drawImage(source, 0, 0, canvas.width, canvas.height);
    cameraOff();
    setStep("sending");
    setError("");
    const photo = await new Promise<Blob | null>((done) => canvas.toBlob(done, "image/jpeg", 0.85));
    try {
      const sent = await api<Result>(`${url}/photo`, {
        method: "POST",
        headers: { "Content-Type": "image/jpeg" },
        body: photo,
      });
      setResult(sent);
      setStep("done");
      onTaken();
    } catch (e) {
      setError(errorText(e));
      setStep("off");
    }
  }

  return (
    <div className="mt-4 rounded border border-zinc-300 p-3">
      {step === "off" && (
        <>
          <p>
            Before you start, we take one photo to check that you are alone, suitably dressed and in
            a suitable place. An AI service checks it and HR can see it. It does not affect your
            score.
          </p>
          <button onClick={turnOn} className="mt-2 underline">
            I agree, turn on my camera
          </button>
        </>
      )}
      {step === "on" && (
        <>
          <video
            ref={video}
            autoPlay
            muted
            playsInline
            onPlaying={() => setShowing(true)}
            className="w-full -scale-x-100 rounded"
          />
          <button
            onClick={take}
            disabled={!showing}
            className="mt-2 rounded bg-zinc-900 px-4 py-2 text-white disabled:opacity-50"
          >
            Take photo
          </button>
        </>
      )}
      {step === "sending" && <p>Checking your photo…</p>}
      {step === "done" && (
        <>
          {result?.tips.length ? (
            <ul className="list-disc pl-5 text-amber-700">
              {result.tips.map((tip) => (
                <li key={tip}>{tip}</li>
              ))}
            </ul>
          ) : (
            <p className="font-medium text-emerald-700">Photo saved. Your camera is now off.</p>
          )}
          {!!result?.tips.length && result.retakes_left > 0 && (
            <button onClick={turnOn} className="mt-2 underline">
              Retake photo
            </button>
          )}
        </>
      )}
      {error && (
        <p role="alert" className="mt-2 text-red-700">
          {error}
        </p>
      )}
    </div>
  );
}
