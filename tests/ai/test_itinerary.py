from ai_engine.itinerary import Itinerary, compile_plan
from ai_engine.a2ui_validator import A2UIValidator
from ai_engine.catalog import get_catalog
from backend.canvas import apply_messages


def test_generated_itinerary():
    stops = []
    for city, photo in [('Прага', 'prague'), ('Вена', 'vienna')]:
        stops.append(dict(city=city, country='EU', lat=48., lon=16., cover=photo, nightly=99,
                          days=[dict(title='Walk', visits=[dict(title='Park', description='Walk', category='Park',
                                                                price=10, selected=True, photo='')])],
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
