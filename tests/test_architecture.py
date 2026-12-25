"""The kinds of models use the core, and never the other way round nor each other."""
import ast
import sys
from pathlib import Path

import pytest

PACKAGES = Path(__file__).parent.parent / 'packages'
KINDS = [path.name for path in PACKAGES.iterdir() if path.is_dir() and path.name != 'factlabel']


def imported(package):
    for path in (PACKAGES / package / 'src').rglob('*.py'):
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            if isinstance(node, ast.Import):
                yield from (alias.name.split('.')[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                yield node.module.split('.')[0]


def test_the_core_only_needs_python():
    assert set(imported('factlabel')) <= sys.stdlib_module_names


@pytest.mark.parametrize('kind', KINDS)
def test_a_kind_does_not_use_the_others_nor_the_server(kind):
    assert not set(imported(kind)) & ({*KINDS, 'flask', 'flask_app'} - {kind})
