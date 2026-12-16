from ai_engine.itinerary import Itinerary, compile_plan
from ai_engine.a2ui_validator import A2UIValidator
from ai_engine.catalog import get_catalog
from backend.canvas import apply_messages


def test_generated_itinerary():
    stops = []
    for city in ['Прага', 'Вена']:
        stops.append(dict(article=city, reason="Прогулка", city=city, country='EU', lat=48., lon=16., nightly=99,
                          days=[dict(title='Walk', visits=[dict(article='', title='Park', description='Walk', category='Park',
                                                                price=10, selected=True)])],
                          extraDay='Lake', transferToNext='Train'))
    plan = Itinerary(stops=stops, departure='Домой', daily=20, transport=40, currency='€',
                     scope='На двоих', assumptions='Оценка', galleryTitle='Места', guide='Выбери место')
    catalog = get_catalog()
    payload = compile_plan(plan, catalog.catalog_id)
    result = A2UIValidator(catalog).validate(payload, grounded_sources=[])
    assert result.valid, result.errors
    canvas = apply_messages({}, result.sanitized_spec['messages'])
    state = canvas['state']
    for group, item in zip(state['user']['plan']['groups'], state['fixed']['items'], strict=True):
        assert group['id'] == item['group']
        assert group['slots'][0]['itemIds'] == [item['id']]
        assert group['slots'][1]['itemIds'] == []

def test_photos_match_the_subject():
    from ai_engine.itinerary import city_asset, visit_asset
    assert city_asset("Лиссабон") == ""
    assert visit_asset("", "Собор") is None
    assert visit_asset("prague", "Шёнбрунн") is None
    assert visit_asset(city_asset("Вена"), "Дворец Шёнбрунн") == "schonbrunn"


def test_exact_trip_limits():
    from ai_engine.itinerary import limits
    assert limits("на 4 дня и 3 ночи на двоих до 600 евро") == (3, 600)
    assert limits("5 дней и 4 ночи") == (4, None)


def test_streamed_destinations_are_independently_renderable():
    import json
    from ai_engine.itinerary import preview
    from ai_engine.streaming import PreviewStream
    catalog = get_catalog()
    frames = []
    stream = PreviewStream(frames.append, lambda data: preview(data, catalog.catalog_id))
    stop = dict(article="Vienna", reason="Вечер в опере", city="Вена", country="Австрия",
                lat=48.2, lon=16.37, nightly=80, days=[dict(title="Ринг", visits=[])])
    raw = json.dumps(dict(stops=[stop, dict(stop, city="Прага", article="Prague")]))
    for i, char in enumerate(raw):
        stream.feed(raw[:i+1], char)
    assert len(frames) >= 3
    for frame in frames:
        result = A2UIValidator(catalog).validate(dict(messages=[frame]), grounded_sources=[])
        assert result.valid, result.errors
        apply_messages({}, result.sanitized_spec["messages"])


async def test_trip_retry_keeps_compact_contract():
    from ai_engine.agent_loop import run_agent_loop
    from ai_engine.schemas import AgentRequest

    class Client:
        supports_schema = True
        supports_preview = True
        calls = 0

        async def complete_json(self, role, **kwargs):
            if role == "analyst":
                return dict(domain="travel", intent="plan"), {}
            self.calls += 1
            assert "stops" in kwargs["response_schema"]["properties"]
            if self.calls == 1:
                return {"stops": []}, {}
            assert "stops: too_short" in kwargs["system_prompt"]
            stops = [dict(article=city, reason="Прогулка", city=city, country="EU",
                          lat=48., lon=16., nightly=99, days=[
                              dict(title="День", visits=[dict(article="", title="Парк",
                                   description="Прогулка", category="Парк", price=0, selected=True)])
                              for _ in range(3)], extraDay="Озеро", transferToNext="")
                     for city in ("Прага", "Вена")]
            return dict(stops=stops, departure="Домой", daily=20, transport=40, currency="EUR",
                        scope="На двоих", assumptions="Оценка", galleryTitle="Места", guide="Выбери место"), {}

    client = Client()
    request = AgentRequest(session_id="test", query="Спланируй путешествие Прага и Вена на 6 ночей на двоих, карта, фотографии, дни и расходы в евро, без уточнений")
    events = [e async for e in run_agent_loop(request, llm_client=client)]
    assert client.calls == 2, events
    spec, = [e.payload for e in events if e.type == "a2ui_spec"]
    canvas = apply_messages({}, spec["messages"])
    assert canvas["state"]["user"]["plan"]["requestedNights"] == 6


def test_first_complete_city_streams_before_the_day_plan():
    from ai_engine.itinerary import preview
    from ai_engine.streaming import PreviewStream
    frames = []
    catalog = get_catalog()
    stream = PreviewStream(frames.append, lambda data: preview(data, catalog.catalog_id))
    partial = '{"stops":[{"city":"Киото","country":"Япо'
    stream.feed(partial, partial)
    assert frames == []
    delta = 'ния","article":"Kyo'
    stream.feed(partial + delta, delta)
    assert len(frames) == 1
    assert "Киото · Япония" in str(frames[0])
    assert "Kyo" not in str(frames[0])
    checked = A2UIValidator(catalog).validate(dict(messages=frames), grounded_sources=[])
    assert checked.valid, checked.errors
    apply_messages({}, checked.sanitized_spec["messages"])
