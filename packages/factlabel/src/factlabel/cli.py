"""The command line, the same for every kind of model."""
import argparse
import json
import sys
from typing import Optional, Type

from .dataset import DatasetLabel
from .exceptions import FactLabelError
from .label import FactLabel


def main(label_class: Type[FactLabel], arguments: Optional[list[str]] = None) -> int:
    kind = label_class.kind
    parser = argparse.ArgumentParser(description=f'Fact label of a {kind.name}.')
    parser.add_argument('model', help=f"file ({', '.join(kind.readers)}), http(s) URL, or ZIP "
                                      'file with several models')
    parser.add_argument('-o', '--output', help='also write the label to this JSON file')
    parser.add_argument('--light', action='store_true', help='without the expensive metrics')
    for field in kind.fields:
        parser.add_argument(f'--{field.lower()}', help=f'{field.lower()} shown in the label')
    options = parser.parse_args(arguments)
    try:
        if options.model.lower().endswith('.zip'):
            data = DatasetLabel.from_zip(label_class, options.model, options.light).to_json()
            print(json.dumps(data, indent=4, ensure_ascii=False))
        else:
            read = (label_class.from_url if options.model.startswith(('http://', 'https://'))
                    else label_class.from_path)
            label = read(options.model, options.light)
            label.set_metadata(**{field.lower(): value for field in kind.fields
                                  if (value := getattr(options, field.lower())) is not None})
            data = label.to_json()
            print(label)
    except (FactLabelError, OSError) as error:
        print(error, file=sys.stderr)
        return 1
    if options.output:
        with open(options.output, 'w', encoding='utf-8') as file:
            json.dump(data, file, indent=4, ensure_ascii=False)
    return 0
