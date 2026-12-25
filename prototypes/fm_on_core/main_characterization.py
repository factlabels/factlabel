import sys
import logging
import argparse
from typing import Any
import pathlib
import asyncio

from factlabel import FactLabel
from fmfactlabel import FMMetricProvider
from factlabel.utils import ProgressSignal

MODEL_PATH = 'Pizza_z3.uvl'
MODEL_URL = 'https://raw.githubusercontent.com/jmhorcas/AAFMbenchmark/refs/heads/main/resources/models/Pizza_z3.uvl'
#MODEL_URL = 'https://raw.githubusercontent.com/jmhorcas/AAFMbenchmark/refs/heads/main/resources/models/Electricity.uvl'

MODELS_ZIP = 'models.zip'

def handle_progress(signal: ProgressSignal):
    print(f"[{signal.percentage}%] {signal.status}: {signal.message}")


async def main() -> None:
    fm_metrics_provider = FMMetricProvider(on_progress=handle_progress, light_factlabel=False)
    #fact_label = FactLabel.from_path(MODEL_PATH, fm_metrics_provider)
    #fact_label = await FactLabel.from_path_async(MODEL_PATH, fm_metrics_provider, on_progress=handle_progress)
    #fact_label = await FactLabel.from_url_async(MODEL_URL, fm_metrics_provider, on_progress=handle_progress)

    fact_label = await FactLabel.from_zip_async(MODELS_ZIP, fm_metrics_provider, file_extension='.uvl', on_progress=handle_progress)
    print(fact_label)
    fact_label.to_json_file('pizza_fact_label.json')

    


if __name__ == '__main__':
    asyncio.run(main())
