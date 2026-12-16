export const taskIcons = [
  "travel", "exam", "home", "project", "english",
  "wallet", "calendar", "music", "fitness", "code",
  "book", "camera", "shopping", "timer", "idea",
  "health", "cooking", "places", "contacts", "analytics",
  "palette", "car", "science", "video", "nature",
] as const;

export type TaskIcon = typeof taskIcons[number];

// Seed from the persistent task identifier, never from position or display title.
export function taskIconProperties(icon: TaskIcon, taskId: string) {
  let seed = 2166136261;
  for (const char of taskId) {
    seed = Math.imul(seed ^ char.codePointAt(0)!, 16777619);
  }
  function unit() {
    seed = Math.imul(seed ^ (seed >>> 16), 0x45d9f3b);
    return (seed >>> 0) / 4294967296;
  }
  const rotate = Math.round(unit() * 18) - 9;
  const hue = Math.round(unit() * 36) - 18;
  const blur = Math.round(unit() * 35) / 100;
  const saturation = 94 + Math.round(unit() * 16);
  return {
    src: `/scenarios/${icon}.svg`,
    style: {
      rotate: `${rotate}deg`,
      filter: `hue-rotate(${hue}deg) saturate(${saturation}%) blur(${blur}px)`,
    },
  };
}
