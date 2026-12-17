import { useLayoutEffect, useRef, useState } from "react";

const catalog = [
  ["english", "Тренажёр английского", "Диалоги в поездке", "Создай тренажёр английского A2. В лондонском отеле потеряли мою бронь. Помоги заселиться за три шага. На каждом покажи реплику администратора и три варианта ответа. После выбора объясни по-русски, что получилось, и дай попробовать снова. В конце покажи полезные фразы."],
  ["exam", "Тренажёр ЕГЭ", "Профильная математика", "Сделай тренажёр ЕГЭ по профильной математике. Подготовь пять задач с коротким числовым ответом от простого уравнения до производной. Покажи первую задачу с полем ответа и отдельной подсказкой. Принимай десятичную запятую и точку. После проверки раскрой решение по шагам. В конце покажи результат первой попытки и дай пройти только задания с ошибками."],
  ["travel", "Планировщик поездок", "Прага и Вена · 6 дней", "Спланируй поездку в Прагу и Вену на 6 дней для двоих. Любим архитектуру, маленькие кофейни и закаты у воды. Начни с фотографий обоих городов и объясни, где лучше задержаться. Покажи маршрут на карте, переезд поездом и готовый план по дням. Предложи места с фото, которые можно добавить в план. Хочу делить пять ночей между городами и сразу видеть, как меняются программа и примерные расходы на двоих в евро без перелётов."],
  ["home", "Планировщик комнаты", "Расстановка мебели", "Помоги обустроить студию 4 × 5 м. Нарисуй план сверху в масштабе с окном сверху и дверью внизу слева. Расставь кровать, шкаф, кресло и рабочий стол у окна, оставь проход. Хочу двигать мебель прямо на плане пальцем или мышью, поворачивать выбранный предмет на 90° и видеть подсветку пересечений. Не выпускай мебель за стены. Дай вернуться к исходному варианту."],
  ["project", "Доска задач", "Сроки и статусы", "Собери доску подготовки к открытию кофейни через неделю. Распредели восемь конкретных задач по колонкам «В планах», «В работе» и «Готово». На карточках покажи ответственного и срок, выдели просроченные дела. Хочу добавлять задачи, менять срок и переносить карточки между колонками даже с телефона. При каждом переносе обновляй счётчики и долю готовых дел."],
  ["football", "Тактическая доска", "Футбол · 11 на поле", "Сделай тактическую доску для футбола. Нарисуй вертикальное зелёное поле 360 × 520 с полосами газона, разметкой и воротами. Расставь 11 игроков по схеме 4-3-3. Фишки диаметром 40 с читаемыми номерами, вратарь другого цвета. Хочу перетаскивать игроков пальцем или мышью в пределах поля, переключаться на 4-4-2 с теми же номерами и возвращать исходную расстановку."],
  ["receipt", "Калькулятор чека", "Ужин на троих", "Раздели чек после ужина. Аня заплатила за всех. Пицца за 1200 ₽ на Аню, Макса и Дашу, кофе за 300 ₽ только Максу, салат за 450 ₽ Даше. Покажи сразу, кто сколько переводит Ане. Под каждым блюдом дай выбрать участников касанием по имени. Дели стоимость поровну между выбранными, пересчитывай переводы сразу. Хочу добавлять блюда и видеть, если позицию забыли разделить."],
  ["cinema", "Подборщик фильмов", "8 фильмов · 1 победитель", "Сделай дуэль фильмов на вечер. Подбери 8 реальных фильмов разных жанров до двух часов. Покажи одну пару за раз. На каждой карточке дай год, хронометраж и одну яркую деталь без спойлеров. Нажимаю на карточку, оба фильма уходят из начала очереди, победитель попадает в конец. Покажи ход турнира, дай отменить выбор. Через 7 дуэлей покажи победителя и путь к финалу."],
  ["pixel", "Пиксельный редактор", "Холст 8 × 8", "Сделай пиксельный редактор с квадратным холстом 8 × 8. Начни с красного сердца с бликом на светлом фоне. Рядом покажи миниатюру рисунка без сетки, которая меняется с каждым штрихом. Хочу выбирать из восьми цветов, видеть активный оттенок, закрашивать клетки касанием, стирать и отменять последний штрих."],
  ["coffee", "Кофейный блокнот", "Рецепт для воронки", "Собери блокнот рецептов кофе для воронки. Начни с 18 г кофе и 288 г воды. Разбей заваривание на четыре вливания, первое для смачивания зерна. Для каждого покажи время, сколько долить и что увижу на весах. При смене дозы или пропорции пересчитай все шаги. Хочу сохранить вариант с названием и оценкой вкуса, а потом открыть его снова."],
  ["habit", "Трекер привычек", "Неделя по дням", "Сделай трекер привычек на неделю. Покажи семь дней и три привычки с разными целями за неделю — пять прогулок, семь дней чтения и три зарядки. Дай отметить или снять выполнение одним касанием. Рядом с каждой привычкой покажи, сколько осталось до цели, и выдели достигнутые цели. Хочу добавлять свои привычки с целью и листать недели без потери отметок."],
  ["luggage", "Чек-лист в дорогу", "Четыре дня у моря", "Собери чек-лист для четырёх дней у моря с одной ручной кладью. Подбери 12 вещей по категориям с количеством. Отдельно отметь, что нужно положить утром перед выходом. Хочу отмечать собранное, добавлять свои вещи и скрывать упакованные. Показывай остаток по категориям и общий прогресс. Когда всё собрано, дай проверить полный список."],
  ["score", "Табло матча", "Настольный теннис", "Сделай табло настольного тенниса для Саши и Жени до двух выигранных партий. Две контрастные половины с крупными цифрами, касание добавляет очко. Подсвети подающего. Подача меняется через два очка, с 10:10 через одно. Партия до 11 с преимуществом в два. Сохраняй счёт партий, дай отменить последнее очко даже после победы. В конце предложи реванш."],
  ["cards", "Карточки испанского", "Фразы для кафе", "Собери колоду из 12 испанских фраз для кафе от заказа до оплаты. Начни с одной крупной карточки на испанском. Касанием открываю перевод и короткую реплику официанта с переводом. По кнопке «Знаю» убери фразу из очереди, по «Повторить» верни в конец. Покажи, сколько фраз осталось, и дай пройти колоду заново после последней."],
  ["dice", "Генератор идей", "Чем заняться вечером", "Сделай генератор идей для вечера вдвоём. Придумай 12 занятий дома и на улице, включая бесплатные. Сразу покажи одну идею с первым шагом, длительностью и примерной ценой на двоих. Хочу выбирать место и бюджет, листать подходящие идеи без повторов и сохранять любимые в отдельную подборку. Когда варианты закончатся, дай начать круг заново."],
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
  const hasAutoTurned = useRef(false);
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
    if (scenarios !== catalog) {
      const hover = window.matchMedia("(hover: hover)");
      let autoTimer = 0;
      function scheduleAutoTurn(delay: number) {
        clearTimeout(autoTimer);
        autoTimer = window.setTimeout(() => {
          if (!document.hidden && !reduced.matches && !node?.closest("[data-motion=false]")
            && !drag && !wheelTimer && !node?.contains(document.activeElement)
            && !(hover.matches && node?.matches(":hover"))) {
            // The right neighbour moves left along the top of the wheel.
            hasAutoTurned.current = true;
            goal = Math.round(pos) + 1;
            wake();
          }
          scheduleAutoTurn(5500);
        }, delay);
      }
      scheduleAutoTurn(hasAutoTurned.current ? 5500 : 1100);
      const postpone = () => scheduleAutoTurn(5500);
      for (const event of ["pointerdown", "pointerup", "pointerleave", "wheel", "focusout"]) {
        node.addEventListener(event, postpone, { ...options, passive: true });
      }
      document.addEventListener("visibilitychange", postpone, options);
      controller.signal.addEventListener("abort", () => clearTimeout(autoTimer));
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
