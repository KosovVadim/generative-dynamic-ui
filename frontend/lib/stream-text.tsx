import { createContext, useContext } from "react";

export const Streaming = createContext(false);

export function StreamText({ text }: { text: string }) {
  const streaming = useContext(Streaming);
  if (!streaming || typeof text !== "string") return <>{text}</>;
  // Stable keys keep previous words in place as the last word grows.
  return <>{text.split(/(\s+)/).map((part, i) => i % 2 ? part :
    <span key={i} className="stream-word" style={{ animationDelay: Math.min(i * 12, 144) + "ms" }}>{part}</span>
  )}</>;
}
