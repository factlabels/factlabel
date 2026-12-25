"""The command line, the same for every kind of model."""
import argparse
import asyncio
import json
import sys
from typing import Optional, Type

from .exceptions import FactLabelError
from .label import FactLabel, json_to_text
from .service import Service


def main(label_class: Type[FactLabel], arguments: Optional[list[str]] = None) -> int:
    kind = label_class.kind
    parser = argparse.ArgumentParser(description=f'Fact label of a {kind.name}.')
    parser.add_argument('model', help=f"file ({', '.join(kind.readers)}), http(s) URL, or ZIP "
                                      'file with several models')
    parser.add_argument('-o', '--output', help='also write the label to this JSON file')
    parser.add_argument('--light', action='store_true', help='only the structural metrics, the fastest')
    for field in kind.fields:
        parser.add_argument(f'--{field.lower()}', help=f'{field.lower()} shown in the label')
    options = parser.parse_args(arguments)
    service = Service(label_class)
    get_label = (service.label_of_url if options.model.startswith(('http://', 'https://'))
                 else service.label_of_file)
    try:
        label = asyncio.run(get_label(options.model, options.light))
    except (FactLabelError, OSError) as error:
        print(error, file=sys.stderr)
        return 1
    label.set_metadata(**{field.lower(): value for field in kind.fields
                          if (value := getattr(options, field.lower())) is not None})
    data = label.to_json()
    print(json_to_text(data))
    for model, error in data.get('dataset', {}).get('failures', {}).items():
        print(f'\n{model} is not included: {error}', file=sys.stderr)
    if options.output:
        with open(options.output, 'w', encoding='utf-8') as file:
            json.dump(data, file, indent=4, ensure_ascii=False)
    return 0
