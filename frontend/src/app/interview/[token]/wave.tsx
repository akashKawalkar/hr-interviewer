"use client";

import { type RefObject, useEffect, useRef } from "react";

export type WaveState = "idle" | "listening" | "thinking" | "speaking";

const SIZE = 150; // on screen, smaller on a short window; the drawing itself is laid out on a 140 by 140 square
const SHAPES: Record<WaveState, { amp: number; freq: number; speed: number }> = {
  idle: { amp: 4, freq: 0.02, speed: 0.025 },
  listening: { amp: 10, freq: 0.04, speed: 0.05 },
  thinking: { amp: 6, freq: 0.06, speed: 0.09 },
  speaking: { amp: 19, freq: 0.05, speed: 0.11 },
};

/**
 * The circular voice wave that stands for the interviewer. While it speaks, the height of the
 * waves follows `level`, its loudness from 0 to 1 (null when that is not known).
 */
export function Wave({ state, level }: { state: WaveState; level: RefObject<number | null> }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const now = useRef(state);
  useEffect(() => {
    now.current = state;
  });

  useEffect(() => {
    const element = canvas.current;
    const context = element?.getContext("2d");
    if (!element || !context) return;
    const scale = (SIZE * window.devicePixelRatio) / 140;
    element.width = element.height = 140 * scale;
    context.scale(scale, scale);
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let time = 0;
    let height: number = SHAPES.idle.amp;
    let frame = 0;

    function draw() {
      // Taken off the screen, but not yet cleaned up: there are no colours to read.
      if (!element?.isConnected || !context) return;
      const { amp, freq, speed } = SHAPES[now.current];
      const loud = level.current;
      const target = now.current === "speaking" && loud !== null ? 3 + loud * 24 : amp;
      height += (target - height) * 0.25; // no jumps between states
      if (!still) time += speed;
      const styles = getComputedStyle(element); // the colours change with the theme
      const colour = (name: string) => styles.getPropertyValue(name).trim();

      context.clearRect(0, 0, 140, 140);
      context.save();
      context.beginPath();
      context.arc(70, 70, 66, 0, Math.PI * 2);
      context.clip();
      const fill = context.createRadialGradient(52, 46, 10, 70, 70, 70);
      fill.addColorStop(0, colour("--wave-inner"));
      fill.addColorStop(1, colour("--wave-outer"));
      context.fillStyle = fill;
      context.fillRect(0, 0, 140, 140);
      ["--wave-1", "--wave-2", "--wave-3"].forEach((name, index) => {
        context.beginPath();
        for (let x = 4; x <= 136; x += 2) {
          const fade = Math.sin(((x - 4) / 132) * Math.PI);
          const y = 70 + Math.sin(x * freq + time * (1 + index * 0.4) + index) * height * fade;
          if (x === 4) context.moveTo(x, y);
          else context.lineTo(x, y);
        }
        context.strokeStyle = colour(name);
        context.lineWidth = 1.8;
        context.stroke();
      });
      context.restore();
      context.beginPath();
      context.arc(70, 70, 66, 0, Math.PI * 2);
      context.strokeStyle = colour("--wave-rim");
      context.lineWidth = 1;
      context.stroke();
      frame = requestAnimationFrame(draw);
    }

    draw();
    return () => cancelAnimationFrame(frame);
  }, [level]);

  return <canvas ref={canvas} aria-hidden="true" style={{ width: `min(${SIZE}px, 22vh)`, height: `min(${SIZE}px, 22vh)` }} />;
}
