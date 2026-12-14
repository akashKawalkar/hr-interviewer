import type { RefObject } from "react";

/** How loud the microphone is right now. The caller scales the bar directly, without a redraw. */
export function Meter({ bar, active }: { bar: RefObject<HTMLDivElement | null>; active: boolean }) {
  return (
    <div className="mt-2 h-3 w-full overflow-hidden rounded-full bg-zinc-100" aria-hidden="true">
      <div
        ref={bar}
        className={`h-full origin-left scale-x-0 transition-transform duration-75 ${
          active ? "bg-emerald-500" : "bg-zinc-400"
        }`}
      />
    </div>
  );
}
