import type { RefObject } from "react";

/** How loud the microphone is right now. The caller scales the bar directly, without a redraw. */
export function Meter({ bar, active }: { bar: RefObject<HTMLDivElement | null>; active: boolean }) {
  return (
    <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-line" aria-hidden="true">
      <div
        ref={bar}
        className={`h-full origin-left scale-x-0 transition-transform duration-75 ${
          active ? "bg-accent" : "bg-muted"
        }`}
      />
    </div>
  );
}
