"""Validate A2UI catalog definitions and agent-to-renderer examples."""

import argparse
import json
from pathlib import Path
from urllib.parse import urljoin

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource


def read_json(path):
    return json.loads(path.read_text())


def load_validators(catalog_path, spec):
    catalog = read_json(catalog_path)
    common = read_json(spec / 'common_types.json')
    wire = read_json(spec / 'agent_to_renderer.json')
    registry = Registry().with_resources(
        (uri, Resource.from_contents(document))
        for uri, document in {
            common['$id']: common,
            urljoin(wire['$id'], 'catalog.json'): catalog,
            catalog['$id']: catalog,
            urljoin(catalog['$id'], 'common_types.json'): common,
        }.items()
    )
    schema_validator = Draft202012Validator(read_json(spec / 'catalog_definition.json'))
    schema_validator.validate(catalog)
    return catalog, Draft202012Validator(wire, registry=registry, format_checker=FormatChecker())


def validate_example(path, catalog, validator):
    surfaces = set()
    for line, message in enumerate(read_json(path), start=1):
        try:
            validator.validate(message)
            if 'createSurface' in message:
                surface = message['createSurface']
                if surface.get('catalogId') != catalog['catalogId']:
                    raise ValueError(f'Unexpected catalogId: {surface.get("catalogId")}')
                if surface['surfaceId'] in surfaces:
                    raise ValueError(f'Surface already exists: {surface["surfaceId"]}')
                surfaces.add(surface['surfaceId'])
            for operation in ('updateComponents', 'updateDataModel', 'deleteSurface'):
                if operation in message:
                    surface_id = message[operation]['surfaceId']
                    if surface_id not in surfaces:
                        raise ValueError(f'Unknown surfaceId: {surface_id}')
                    if operation == 'deleteSurface':
                        surfaces.remove(surface_id)
        except (ValueError, KeyError) as error:
            raise ValueError(f'{path}, message {line}: {error}') from error


def main():
    directory = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--catalog', type=Path, default=directory / 'catalog.json')
    parser.add_argument('examples', type=Path, nargs='*')
    args = parser.parse_args()
    catalog, validator = load_validators(args.catalog, directory / 'spec')
    print(f'Catalog valid: {len(catalog["components"])} components, {len(catalog["functions"])} functions')
    for path in args.examples:
        validate_example(path, catalog, validator)
        print(f'Valid: {path}')


if __name__ == '__main__':
    main()
