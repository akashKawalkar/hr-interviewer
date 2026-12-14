"use client";

import { useEffect, useState } from "react";

import { hrHeaders } from "@/lib/hr";

export type PhotoResult = {
  taken_at: string;
  checked: boolean;
  people?: number;
  dress_suitable?: boolean;
  setting_suitable?: boolean;
  note?: string;
};

/** The photo taken before the interview, with what the AI saw in it. */
export function Photo({ url, result }: { url: string; result: PhotoResult }) {
  const [source, setSource] = useState("");

  // The photo needs the passcode header, so it cannot be a plain link.
  useEffect(() => {
    let made = "";
    let gone = false;
    fetch(`${url}/photo`, { headers: hrHeaders() })
      .then((response) => (response.ok ? response.blob() : Promise.reject()))
      .then((blob) => {
        if (gone) return;
        made = URL.createObjectURL(blob);
        setSource(made);
      })
      .catch(() => {});
    return () => {
      gone = true;
      if (made) URL.revokeObjectURL(made);
    };
  }, [url, result.taken_at]);

  const rows: [string, string, boolean][] = result.checked
    ? [
        ["People in view", String(result.people), result.people === 1],
        ["Dress", result.dress_suitable ? "suitable" : "check", !!result.dress_suitable],
        ["Setting", result.setting_suitable ? "suitable" : "check", !!result.setting_suitable],
      ]
    : [];

  return (
    <div className="mt-2 flex flex-wrap gap-4">
      {source && (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={source} alt="Taken before the interview" className="w-56 rounded" />
      )}
      <div>
        {!result.checked && <p>The AI could not check this photo. Please look at it yourself.</p>}
        {rows.map(([label, value, fine]) => (
          <p key={label}>
            {label}: <span className={fine ? "" : "font-medium text-amber-700"}>{value}</span>
          </p>
        ))}
        {result.note && <p className="mt-1">{result.note}</p>}
        <p className="mt-2 text-sm text-zinc-500">
          An AI&apos;s view of one photo. Not part of the score, and it cannot show who is off camera.
        </p>
      </div>
    </div>
  );
}
