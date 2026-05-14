import sys
import logging
import argparse
from typing import Any
import pathlib

from factlabel import FactLabel
from fmfactlabel import FMMetricProvider


MODEL_PATH = 'Pizza_z3.uvl'


def main() -> None:
    fm_metrics_provider = FMMetricProvider()
    fact_label = FactLabel.from_path(MODEL_PATH, fm_metrics_provider)
    print(fact_label)

if __name__ == '__main__':
    main()
