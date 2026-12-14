/** Showing the interviewer's words in step with its voice. */

import type { Frame } from "./mic";

const words = (text: string) => text.match(/\S+\s*/g) ?? [];

/**
 * How many words of the message have been spoken. The server says which words are in the piece
 * of audio that is playing; within it, longer words are taken to last longer.
 */
export function spokenWords(text: string, { before, count, fraction }: Frame): number {
  const piece = words(text).slice(before, before + count);
  const total = piece.reduce((sum, word) => sum + word.length, 0);
  let passed = 0;
  let spoken = 0;
  for (const word of piece) {
    if (passed > fraction * total) break;
    passed += word.length;
    spoken += 1;
  }
  return before + spoken;
}

/** The text cut into what has been spoken and what is still to come. */
export function split(text: string, spoken: number): [string, string] {
  const all = words(text);
  return [all.slice(0, spoken).join(""), all.slice(spoken).join("")];
}
