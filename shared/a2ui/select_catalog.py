"""Emit an A2UI catalog for an explicitly selected set of capabilities."""

import argparse
import hashlib
import json
from pathlib import Path


def select_catalog(catalog, component_names, function_names):
    selected = {}
    definitions = {}
    for kind, requested in [('components', component_names), ('functions', function_names)]:
        names = sorted(set(requested))
        unknown = set(names) - catalog[kind].keys()
        if unknown:
            raise ValueError(f'Unknown {kind}: {", ".join(sorted(unknown))}')
        selected[kind] = {name: catalog[kind][name] for name in names}
        union_key = 'anyComponent' if kind == 'components' else 'anyFunction'
        definitions[union_key] = (
            {'oneOf': [{'$ref': f'#/{kind}/{name}'} for name in names]} if names else False
        )

    def collect(schema):
        if isinstance(schema, list):
            for entry in schema:
                collect(entry)
        elif isinstance(schema, dict):
            ref = schema.get('$ref', '')
            if ref.startswith('#/$defs/'):
                name = ref.removeprefix('#/$defs/').split('/')[0]
                if name not in definitions:
                    definitions[name] = catalog['$defs'][name]
                    collect(definitions[name])
            for value in schema.values():
                collect(value)

    collect(selected)
    scope = {'protocolVersion': catalog['protocolVersion'], **selected, '$defs': definitions}
    digest = hashlib.sha256(
        json.dumps(scope, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()[:16]
    catalog_id = f"{catalog['catalogId']}/subset-{digest}"
    result = {
        '$schema': catalog['$schema'], '$id': catalog_id, 'catalogId': catalog_id,
        **scope,
        'instructions': (
            'Генерируй A2UI 1.0 только по этому каталогу и используй его catalogId в createSurface. '
            'Каждое сообщение имеет version "1.0". Идентификатор корневого компонента — root. '
            'Компоненты передаются плоским списком и ссылаются друг на друга через id. '
            'Для чтения данных используй @path с JSON Pointer, для функции — @call с args. '
            'Двусторонние привязки и локальные операции записи допустимы только для разрешённых путей. '
            'Для серверных событий используй только отдельно переданный список хоста. '
            'При пустом components заверши попытку генерации поверхности.'
        ),
    }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--catalog', type=Path, default=Path(__file__).with_name('catalog.json'))
    parser.add_argument('--components', nargs='*', default=[])
    parser.add_argument('--functions', nargs='*', default=[])
    args = parser.parse_args()
    catalog = json.loads(args.catalog.read_text())
    try:
        selected = select_catalog(catalog, args.components, args.functions)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(selected, ensure_ascii=False, separators=(',', ':')))


if __name__ == '__main__':
    main()
