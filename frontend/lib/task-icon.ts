export const taskIcons = [
  "football", "receipt", "cinema", "pixel", "coffee",
  "habit", "luggage", "score", "cards", "dice",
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

// Presentation only. Never route generation based on these matches.
const topics: Record<TaskIcon, [string, RegExp, string]> = {
  football: ["Футбол", /футбол|тактическ.{1,5} дос|расставь игроков|soccer/, "#c6f9dd"],
  receipt: ["Общий счёт", /раздели.{0,4} (чек|сч[её]т)|дел[её]ж чека|кто кому должен/, "#cff6ff"],
  cinema: ["Кино", /кинодуэл|дуэл.{1,4} фильм|выб.{1,5} фильм/, "#ffdcf0"],
  pixel: ["Пиксель-арт", /пиксел|pixel art/, "#ffdae5"],
  coffee: ["Кофе", /завари.{0,5} кофе|рецепт.{0,5} кофе|эспрессо/, "#ffe3cb"],
  habit: ["Привычки", /привыч|habit/, "#e6fbc4"],
  luggage: ["Багаж", /чемодан|ручн.{1,3} клад|багаж/, "#ffedbc"],
  score: ["Матч", /теннис|сч[её]т матча|спортивное табло/, "#ffdcd1"],
  cards: ["Карточки", /колод.{1,3} из|флеш.?карт|испанск.{1,5} фраз|flashcard/, "#eee1ff"],
  dice: ["Досуг", /идей для вечера|чем заняться вечером|жеребь[её]вк/, "#dfe4ff"],
  travel: ["Поездки", /поездк|поехать|путешеств|маршрут|отпуск|праг[аеу]|travel|trip|куда съездить/, "#ceeaff"],
  exam: ["Учёба", /егэ|огэ|экзамен|математик|урок|учёб|учеб|exam/, "#ffe5d4"],
  home: ["Интерьер", /мебел|квартир|ремонт|интерьер|планировк/, "#cff4e7"],
  project: ["Задачи", /доска|доску|задач|проект|канбан|питч|kanban|todo/, "#ffe1ef"],
  english: ["Языки", /английск|испанск|язык|словари|english|французск/, "#ebdcff"],
  wallet: ["Финансы", /расход|финанс|доход|бюджет|долг|платёж|платеж|трат[ыа]|инвести|кредит/, "#cdffeb"],
  calendar: ["Расписание", /план на недел|календар|расписани|смен[ыау]|график смен|план дня|schedule/, "#ffdcdf"],
  music: ["Музыка", /музык|ритм|трек[аио]?\s|песн|аккорд|барабан|плейлист|концерт|music/, "#eadbff"],
  fitness: ["Спорт", /трениров|спорт|фитнес|пробеж|футбол|марафон|workout/, "#e9f9ca"],
  code: ["Разработка", /\b(api|mcp|html|python|js|sql|code)\b|промпт|разработк|программиров|код[ау]?\s/, "#d4ecff"],
  book: ["Книги", /книг|книжн|библиотек|чтени|читать|литератур|book/, "#ffebcd"],
  camera: ["Фото", /фото|снимк|выставк|камер|photo/, "#dce2ff"],
  shopping: ["Покупки", /покуп|купить|магазин|товар|заказ|shopping/, "#ffdcf1"],
  timer: ["Таймер", /таймер|секундомер|помодоро|pomodoro|timer|фокус/, "#cdf8fb"],
  idea: ["Идеи", /иде[яиюй]|мысл|заметк|наброс|brainstorm/, "#fff2c7"],
  health: ["Здоровье", /здоров|дневник сна|самочувств|лекарств|симптом|давлени|сон\s|health/, "#ffdae1"],
  cooking: ["Кулинария", /рецепт|питани|меню|кулинар|готовить|блюд|рацион|ужин|завтрак/, "#ffebcd"],
  places: ["Места", /места|кофейн|кафе|ресторан|музе[йяи]|достопримеч|карта города/, "#d7edff"],
  contacts: ["Контакты", /контакт|клиент|команд[ыау]|сотрудник|волонтёр|волонтер|crm/, "#e7d5ff"],
  analytics: ["Аналитика", /анализ|аналитик|метрик|отч[её]т|статистик|продаж|диаграмм|сравн/, "#d4f7ed"],
  palette: ["Дизайн", /дизайн|палитр|цвет[аоу]?\s|контраст|рисован|логотип|макет|figma/, "#ffdfef"],
  car: ["Авто", /автомоб|машин[уыа]|бензин|авто\s|парковк/, "#dae4ff"],
  science: ["Наука", /наук|хими|физик|биолог|лаборатор|эксперимент|исследован/, "#cff6fa"],
  video: ["Видео", /видео|кино|фильм|монтаж|ролик|сериал|youtube/, "#ffded8"],
  nature: ["Природа", /растени|садов|рассад|природ|полив|огород|цвето[кв]/, "#e1f6c9"],
};

export function describeTask(title: string, id: string) {
  const text = title.toLowerCase() + " ";
  const icon = taskIcons.find(key => topics[key][1].test(text));
  const [label, , tint] = topics[icon ?? "idea"];
  return { ...taskIconProperties(icon ?? "idea", id), tint, label: icon ? label : "" };
}
