import { useLayoutEffect, useRef, useState } from "react";

const catalog = [
  ["english", "Тренажёр английского", "Диалоги в поездке", "Создай тренажёр английского с диалогами для поездки"],
  ["exam", "Тренажёр ЕГЭ", "Профильная математика", "Сделай тренажёр ЕГЭ по профильной математике с проверкой ответов"],
  ["travel", "Планировщик поездок", "Прага и Вена · 6 дней", "Спланируй поездку в Прагу и Вену на 6 дней"],
  ["home", "Планировщик комнаты", "Расстановка мебели", "Помоги расставить мебель на плане квартиры. Хочу двигать её прямо на плане"],
  ["project", "Доска задач", "Сроки и статусы", "Собери доску задач со сроками и статусами. Хочу переносить задачи между колонками"],
  ["football", "Тактическая доска", "Футбол · 11 на поле", "Сделай тактическую доску для футбола. Нарисуй вертикальное зелёное поле с разметкой и воротами, ширина 360 и высота 520. Игроки — крупные фишки диаметром 40 с читаемыми номерами. Расставь 11 игроков с номерами по схеме 4-3-3, включая вратаря. Хочу перетаскивать каждого прямо по полю пальцем или мышью, переключаться на 4-4-2 и сбрасывать расстановку."],
  ["receipt", "Калькулятор чека", "Ужин на троих", "Раздели чек после ужина. Аня заплатила за всех. Пицца 1200 на Аню, Макса и Дашу, кофе 300 только Максу, салат 450 Даше. Хочу менять участников каждого блюда, добавлять позиции и сразу видеть, кто сколько переводит Ане."],
  ["cinema", "Подборщик фильмов", "8 фильмов · 1 победитель", "Сделай дуэль фильмов на вечер. Подбери 8 фильмов разных жанров. Покажи только первые два с годом и коротким описанием. После выбора убери оба фильма из начала очереди и верни победителя в конец. Так за 7 выборов останется один фильм. Дай отменять последний выбор."],
  ["pixel", "Пиксельный редактор", "Холст 8 × 8", "Сделай пиксельный редактор 8 на 8. Начни с красного сердца на светлом фоне. Выбираю цвет из палитры и касаюсь клеток, чтобы их закрасить. Добавь ластик и отмену последнего штриха."],
  ["coffee", "Кофейный блокнот", "Рецепт для воронки", "Собери мой блокнот рецептов кофе для воронки. Начни с 18 г кофе, 288 г воды и четырёх вливаний. Меняю массу кофе и пропорцию, вижу вес воды на каждом шаге и показания весов нарастающим итогом. Хочу сохранять рецепты с оценкой вкуса."],
  ["habit", "Трекер привычек", "Неделя по дням", "Сделай недельный трекер привычек. Прогулка, чтение, зарядка. Хочу отмечать каждый день касанием, видеть прогресс по каждой привычке, добавлять свои и листать недели без потери отметок."],
  ["luggage", "Чек-лист в дорогу", "Четыре дня у моря", "Сделай интерактивный список вещей на четыре дня у моря. Раздели по категориям и заполни 12 вещами. Хочу отмечать собранное, добавлять своё, скрывать упакованное и видеть, сколько ещё осталось собрать."],
  ["score", "Табло матча", "Настольный теннис", "Сделай табло для настольного тенниса до двух выигранных партий. Очки добавляются нажатием на крупный счёт игрока. Партия до 11 с преимуществом в два очка. Покажи подающего, дай отменить последнее очко и начать новый матч."],
  ["cards", "Карточки испанского", "Фразы для кафе", "Собери колоду из 12 испанских фраз для заказа в кафе. Показывай одну фразу за раз, по нажатию открывай перевод. Знакомые убирай из очереди, сложные возвращай в конец. Покажи остаток и дай повторить колоду."],
  ["dice", "Генератор идей", "Чем заняться вечером", "Сделай генератор идей для вечера вдвоём. Придумай 12 разных занятий дома и на улице с примерной ценой на двоих. Выбираю место и бюджет, получаю одну подходящую идею за раз без повторов, сохраняю понравившиеся."],
] as const;

function shuffled() {
  const result = [...catalog];
  for (let i = result.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [result[i], result[j]] = [result[j], result[i]];
  }
  return result;
}

const iconScale: Partial<Record<typeof catalog[number][0], number>> = {
  english: .87, exam: .85, travel: .93, home: .87, project: .86,
};

const count = catalog.length;
const wrap = (n: number) => ((n % count) + count) % count;
const distance = (n: number) => wrap(n + count / 2) - count / 2;
const clamp = (n: number, max: number) => Math.max(-max, Math.min(max, n));

export function Scenarios({ mobile, visible, choose }: {
  mobile: boolean; visible: boolean; choose: (prompt: string) => void;
}) {
  const rail = useRef<HTMLDivElement>(null);
  // Shuffle after hydration, once per new composer. Typing and resizing keep the order.
  const [scenarios, setScenarios] = useState<readonly typeof catalog[number][]>(catalog);
  useLayoutEffect(() => { setScenarios(shuffled()); }, []);
  const introDone = useRef(false);
  const position = useRef(0);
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
        const offscreen = a >= 2.5;
        if (card.hidden !== offscreen) card.hidden = offscreen;
        if (offscreen) {
          card.tabIndex = -1;
          return;
        }
        const x = step * d * (1 - .023 * a * a);
        const y = (mobile ? 19 : 21) * a ** 1.85;
        const scale = (1 - .085 * a - .02 * a * a) * (1 - .036 * press * (1 - k));
        card.style.transform = `perspective(950px) translate3d(${x}px,${y}px,0) rotateZ(${d * (mobile ? 10 : 9)}deg) rotateY(${-d * 10}deg) scale(${scale})`;
        card.style.opacity = String(Math.max(0, (1 - .12 * a) * Math.min(1, (2.5 - a) * 2.7)));
        card.style.zIndex = String(100 - Math.round(a * 30));
        card.tabIndex = index === wrap(Math.round(pos)) ? 0 : -1;
        const icon = card.firstElementChild as HTMLElement;
        icon.style.transform = `translate(${-d * 4}px,${-3 * k}px) rotate(${-d * 4 + clamp(velocity * 1.2, 6)}deg) scale(${iconScale[scenarios[index][0]] ?? .88})`;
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
      onChoose.current(scenarios[index][3]);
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
    if (scenarios !== catalog && !introDone.current) {
      const intro = window.setTimeout(() => {
        introDone.current = true;
        if (document.hidden || reduced.matches || node.closest("[data-motion=false]")) return;
        // The right neighbour moves left along the top of the wheel.
        goal = Math.round(pos) + 1;
        wake();
      }, 1100);
      const cancelIntro = () => {
        introDone.current = true;
        clearTimeout(intro);
      };
      for (const event of ["pointerdown", "pointermove", "wheel", "focusin"]) {
        node.addEventListener(event, cancelIntro, { ...options, once: true, passive: true });
      }
      controller.signal.addEventListener("abort", () => clearTimeout(intro));
    }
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
      // Rapid keyboard repeats can outrun the spring and target a hidden card.
      if (cards[wrap(goal)].hidden) {
        pos = goal;
        velocity = 0;
        draw();
      }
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
  }, [mobile, visible, scenarios]);

  return <div ref={rail} role="region" aria-label="Быстрые сценарии" className="scenarios" inert={!visible}>
    {scenarios.map(([id, title, caption]) =>
      <button key={id} type="button" className="scenario">
        <img src={`/scenarios/${id}.svg`} alt="" draggable={false} />
        <b>{title}</b><small>{caption}</small>
      </button>)}
  </div>;
}
