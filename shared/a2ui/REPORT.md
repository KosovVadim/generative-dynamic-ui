# Отчёт по каталогу A2UI

**Передача Максиму.** Для тестового UI Generator используется `catalog.json` с проектными компонентами и функциями A2UI 1.0. Для запроса с ограниченным контекстом используется `select_catalog.py`. Для сквозного запуска требуется одинаковый идентификатор каталога и совпадающий список возможностей на стороне генератора, валидатора и клиента.

## Покрытие

| Группа | Имена компонентов в A2UI |
|---|---|
| Компоновка | Row, Column, Grid, Card, Divider, ScrollArea, Tabs, Modal, Accordion, SplitPane, ResizablePanel, Conditional |
| Отображение | Text, Image, Icon, Metric, Badge, ProgressBar, Math, Tooltip, Markdown, Code, Avatar, AudioPlayer, Video |
| Ввод | TextField, NumberInput, TextArea, Button, CheckBox, ChoicePicker, RadioGroup, Select, Slider, DateTimeInput, Switch, RangeSlider, SearchInput, FileInput, ColorPicker, RichTextEditor |
| Коллекции | List, Table, Timeline, EditableDataGrid, SortableList, Kanban, Gallery, Calendar, Matrix, VirtualList, TreeView |
| Визуализация | BarChart, LineChart, PieChart, Map, ScatterPlot, InteractivePlot, Heatmap, SpatialCanvas, NodeGraph, DrawingCanvas, ImageAnnotation |
| Процессы | Stepper, Counter, Pagination, Timer, Stopwatch, Flashcard, Carousel, PlaybackControls |

Включены все визуальные позиции продуктового списка. `Checkbox` и `VideoPlayer` используют стандартные имена протокола `CheckBox` и `Video`. Позиция «Math / LaTeX» имеет одно имя `Math`. Дополнительно включены стандартный `ChoicePicker` и проектный `Conditional`. Варианты `NumberInput`, `TextArea`, `Select` и `RadioGroup` получили отдельные проектные контракты. При выборе возможностей для MVP интерфейс тех же классов задач можно собирать из `TextField` и `ChoicePicker`.

Из 71 компонента **18** опираются на Basic Catalog 1.0, **53** имеют проектные схемы. Контракты стандартных компонентов используют официальные имена и поля. Для Text выбран обычный текст, а Icon ограничен списком разрешённых имён.

| Возможность | Представление |
|---|---|
| DataBinding и Validation | A2UI `@path`, двусторонняя привязка, `@checks` и стандартные функции проверки. |
| ComputedValues и ConditionalVisibility | A2UI `@call`, проектные вычисления, `Conditional` и `chooseText`. |
| StateMutation, ConditionalActions и ActionSequence | Действия A2UI, функции записи и ограниченное пакетное присваивание `applyAssignments`. |
| CollectionOperations и Randomization | `appendItem`, `removeItem`, `updateItem`, `moveItem`, `filterRows`, `sortRows`, `groupRows`, `countItems` и `shuffleRows` с seed. |
| SequenceEngine | `stepIndex`, `itemField`, `numberMatches`, а также Stepper, Pagination, Flashcard и Carousel. |
| TimeEvents, KeyboardEvents и GestureEvents | Контролируются хостом и нативными компонентами. Проектные Timer и Stopwatch описывают пользовательское управление временем. |
| DragAndDrop, Constraints и SelectionModel | SortableList, Kanban и SpatialCanvas, объявленные ограничения значений и управляемые привязки выбора в компонентах. |
| UndoRedo, PersistentState, BackgroundGeneration, StatePreservation, LocalAutosave, ExportData, ImportData, OfflineExecution, Snapshots, Notifications и CrossWorkspaceData | Возможности клиентской оболочки и серверного слоя. Права и доступность определяет приложение. |
| PartialUIUpdates, ResetState и ResponsiveLayout | Сообщения A2UI для обновлений, локальный `resetValue` и нативная адаптивная компоновка. |

## Проверка

- Полный каталог прошёл проверку по официальной `catalog_definition.json`. Все 71 компонент и 35 функций проверены положительными образцами на уровне схемы.
- Шесть примеров проверены по `agent_to_renderer.json` с `common_types.json` и проектным каталогом. Дополнительно проверены обязательные поля, отсутствие неподдерживаемых атрибутов, неизвестные имена, форма двусторонней привязки и исключение компонентов и функций из уменьшенной выборки.
- `resolved-bindings.schema.json` проверен как JSON Schema Draft 2020‑12. Компактный каталог проверен на примере бюджета. Примеры не исполнялись в SDK и модельный генератор не запускался.
- В `main` на проверенном коммите `4fb4067` есть SDD. Исходного реестра рендерера и зафиксированных версий SDK пока нет. Каталог описывает проектные контракты. Продуктовая активация зависит от наличия и проверки соответствующих обработчиков.

## Решения для согласования

В качестве формата взята A2UI 1.0 согласно текущей официальной спецификации. Это версия предлагаемого контракта, а выбор конкретных сборок React SDK, Web Core и Python SDK остаётся результатом сквозной проверки.

Формы новых полей, границы размеров, единицы, события и имена проектных функций предложены в рамках этой работы. Генератор может использовать их на согласованном стенде. Согласование серверных действий, порядка потоковых событий, таблицы разрешённых путей и сроков реализации остаётся на стыках с Максимом и Даней. Оболочка приложения и репозиторий не изменялись.

SDD устанавливает общий лимит 6 000 входных токенов на сборку. Полный каталог предназначен для разработки генератора и как источник контрактов. Для штатного запроса нужно выбирать подтверждённое подмножество и учитывать каталог вместе с системными инструкциями, данными и RAG. Фактический расход токенов через провайдера ещё предстоит измерить.

[SDD проекта](https://github.com/KosovVadim/generative-dynamic-ui/blob/4fb406726c87cc489a54da84ce29cbb50bb2ba8a/docs/spec.md) · [A2UI 1.0](https://a2ui.org/specification/v1.0-a2ui/) · [Официальные схемы](https://a2ui.org/specification/v1.0/schemas/)
