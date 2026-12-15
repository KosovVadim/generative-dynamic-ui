import { useLayoutEffect, useRef } from "react";

const scenarios = [
  ["english", "Тренажёр английского", "Диалоги в поездке", "Создай тренажёр английского с диалогами для поездки"],
  ["exam", "Тренажёр ЕГЭ", "Профильная математика", "Сделай тренажёр ЕГЭ по профильной математике с проверкой ответов"],
  ["travel", "Спланируй путешествие", "Прага и Вена · 6 дней", "Спланируй поездку в Прагу и Вену на 6 дней"],
  ["home", "Расставь мебель", "На плане квартиры", "Помоги расставить мебель на плане квартиры. Хочу двигать её прямо на плане"],
  ["project", "Доска задач", "Сроки и статусы", "Собери доску задач со сроками и статусами. Хочу переносить задачи между колонками"],
] as const;

const count = scenarios.length;
const wrap = (n: number) => ((n % count) + count) % count;
const distance = (n: number) => wrap(n + count / 2) - count / 2;
const clamp = (n: number, max: number) => Math.max(-max, Math.min(max, n));

export function Scenarios({ mobile, visible, choose }: {
  mobile: boolean; visible: boolean; choose: (prompt: string) => void;
}) {
  const rail = useRef<HTMLDivElement>(null);
  const position = useRef(2);
  const onChoose = useRef(choose);
  useLayoutEffect(() => { onChoose.current = choose; });

  useLayoutEffect(() => {
    const node = rail.current;
    if (!node || !visible) return;
    const cards = Array.from(node.querySelectorAll("button"));
    const step = mobile ? 194 : 226;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)");
    let pos = position.current, goal = pos, velocity = 0, press = 0;
    let last = performance.now(), frame = 0, wheelTimer = 0;
    let drag: { id: number; x: number; start: number; time: number; moved: boolean; card: number } | null = null;

    function draw() {
      cards.forEach((card, index) => {
        const d = distance(index - pos), a = Math.abs(d), k = Math.min(1, a);
        const x = step * d * (1 - .023 * a * a);
        const y = (mobile ? 19 : 21) * a ** 1.85;
        const scale = (1 - .085 * a - .02 * a * a) * (1 - .036 * press * (1 - k));
        card.style.transform = `perspective(950px) translate3d(${x}px,${y}px,0) rotateZ(${d * (mobile ? 10 : 9)}deg) rotateY(${-d * 10}deg) scale(${scale})`;
        card.style.opacity = String(Math.max(0, (1 - .12 * a) * Math.min(1, (2.5 - a) * 2.7)));
        card.style.zIndex = String(100 - Math.round(a * 30));
        card.tabIndex = index === wrap(Math.round(pos)) ? 0 : -1;
        const icon = card.firstElementChild as HTMLElement;
        icon.style.transform = `translate(${-d * 4}px,${-3 * k}px) rotate(${-d * 4 + clamp(velocity * 1.2, 6)}deg) scale(${[.87,.85,.93,.87,.86][index]})`;
      });
    }
    function wake() {
      if (!frame) frame = requestAnimationFrame(tick);
    }
    function tick(now: number) {
      frame = 0;
      const dt = Math.min(.032, Math.max(0, (now - last) / 1000));
      last = now;
      const instant = reduced.matches || !!node?.closest("[data-motion=false]");
      press = instant ? 0 : press + ((drag ? 1 : 0) - press) * Math.min(1, dt * 18);
      if (!drag && !wheelTimer) {
        velocity += ((goal - pos) * 198 - velocity * 24) * dt;
        pos += velocity * dt;
        if (instant || (Math.abs(pos - goal) < .0004 && Math.abs(velocity) < .006)) {
          pos = goal;
          velocity = 0;
        }
      }
      draw();
      if ((!drag && !wheelTimer && pos !== goal) || (!instant && Math.abs(press - (drag ? 1 : 0)) > .005)) wake();
    }
    function select(index: number) {
      const d = distance(index - pos);
      if (Math.abs(d) <= .08) onChoose.current(scenarios[index][3]);
      else { goal = Math.round(pos + d); wake(); }
    }
    function down(e: PointerEvent) {
      if (drag || !e.isPrimary || e.button !== 0) return;
      clearTimeout(wheelTimer);
      wheelTimer = 0;
      const target = (e.target as Element).closest("button");
      drag = { id: e.pointerId, x: e.clientX, start: e.clientX, time: performance.now(), moved: false,
        card: target ? cards.indexOf(target) : -1 };
      node?.setPointerCapture(e.pointerId);
      velocity = 0;
      wake();
    }
    function move(e: PointerEvent) {
      if (!drag || drag.id !== e.pointerId) return;
      const time = performance.now(), dx = (drag.x - e.clientX) / step;
      if (Math.abs(e.clientX - drag.start) > 5) drag.moved = true;
      pos += dx;
      velocity = .65 * velocity + .35 * dx * 1000 / Math.max(8, time - drag.time);
      drag.time = time;
      drag.x = e.clientX;
      wake();
    }
    function end(e: PointerEvent) {
      if (!drag || drag.id !== e.pointerId) return;
      const previous = drag;
      drag = null;
      const released = e.type === "pointerup";
      velocity = released && previous.moved && performance.now() - previous.time < 90 ? clamp(velocity, 12) : 0;
      goal = Math.round(pos + velocity * .21);
      if (!previous.moved && released && previous.card >= 0) select(previous.card);
      wake();
    }
    function wheel(e: WheelEvent) {
      if (drag || e.ctrlKey) return;
      const delta = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY;
      if (!delta) return;
      e.preventDefault();
      clearTimeout(wheelTimer);
      if (e.deltaMode || (!e.deltaX && Math.abs(delta) >= 80 && Number.isInteger(delta))) {
        goal = Math.round(goal) + Math.sign(delta);
        wheelTimer = 0;
      } else {
        pos += delta / step;
        goal = Math.round(pos);
        velocity = 0;
        wheelTimer = window.setTimeout(() => { wheelTimer = 0; wake(); }, 105);
      }
      wake();
    }
    const controller = new AbortController();
    const options = { signal: controller.signal };
    node.addEventListener("pointerdown", down, options);
    node.addEventListener("pointermove", move, options);
    node.addEventListener("pointerup", end, options);
    node.addEventListener("pointercancel", end, options);
    node.addEventListener("lostpointercapture", end, options);
    node.addEventListener("wheel", wheel, { ...options, passive: false });
    node.addEventListener("keydown", e => {
      if (!["ArrowLeft","ArrowRight"].includes(e.key)) return;
      e.preventDefault();
      goal = Math.round(goal) + (e.key === "ArrowRight" ? 1 : -1);
      cards[wrap(goal)].focus({ preventScroll: true });
      wake();
    }, options);
    node.addEventListener("click", e => {
      const target = (e.target as Element).closest("button");
      if (!e.detail && target) select(cards.indexOf(target));
    }, options);
    draw();
    return () => {
      controller.abort();
      cancelAnimationFrame(frame);
      clearTimeout(wheelTimer);
      position.current = wrap(Math.round(pos));
    };
  }, [mobile, visible]);

  return <div ref={rail} role="region" aria-label="Быстрые сценарии" className="scenarios" inert={!visible}>
    {scenarios.map(([id, title, caption]) =>
      <button key={id} type="button" className="scenario">
        <img src={`/scenarios/${id}.svg`} alt="" draggable={false} />
        <b>{title}</b><small>{caption}</small>
      </button>)}
  </div>;
}
