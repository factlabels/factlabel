import json
import asyncio
import zipfile
import tempfile
import pathlib
from dataclasses import dataclass
from typing import Any, Optional, Callable

from factlabel import PropertyEntry, MetricsProvider, ProgressSignal
from factlabel import utils
from factlabel.exceptions import FactLabelError, ProviderError, ModelLoadError, MetricComputationError

class FactLabel:

    def __init__(self, provider: MetricsProvider, on_progress: Optional[Callable[[ProgressSignal], None]] = None) -> None:
        self.provider: MetricsProvider = provider
        self.on_progress: Callable[[ProgressSignal], None] = on_progress or utils.noop_progress
        self._progress_percentage: int = 0

        self.metadata: list[PropertyEntry] = []
        self.structural_metrics: list[PropertyEntry] = []
        self.semantic_metrics: list[PropertyEntry] = []

    async def _load_model(self, model_path: str) -> Any:
        await self._notify(ProgressSignal(status="running", message="Loading model...", percentage=self._progress_percentage))
        try:
            model = await self.provider.load_model(model_path)
        except Exception as e:
            await self._notify(ProgressSignal(status="error", message=f"Error loading model: {str(e)}", percentage=self._progress_percentage))
            raise ModelLoadError(f"Error loading model {model_path}: {str(e)}")
        return model
    
    @classmethod
    def from_path(cls, path: str, provider: MetricsProvider) -> 'FactLabel':
        return asyncio.run(FactLabel.from_path_async(path, provider))

    @classmethod
    async def from_path_async(cls, path: str, provider: MetricsProvider, on_progress: Optional[Callable[[ProgressSignal], None]] = None) -> 'FactLabel':
        fact_label = cls(provider, on_progress)
        fact_label._progress_percentage = 10
        model = await fact_label._load_model(path)
        await fact_label.generate(model)
        return fact_label
    
    # @classmethod
    # def from_zip(cls, zip_path: str, provider: MetricsProvider) -> 'FactLabel':
    #     return asyncio.run(FactLabel.from_zip_async(zip_path, provider))

    # @classmethod
    # async def from_zip_async(cls, zip_path: str, file_extension: str, provider: MetricsProvider) -> 'FactLabel':
    #     with zipfile.ZipFile(zip_path, 'r') as zip_ref:
    #         valid_files = [file for file in zip_ref.namelist() if file.endswith(file_extension)]
            
    #         with tempfile.TemporaryDirectory() as tmp_dir:
    #             for i, filename in enumerate(valid_files):
    #                 zip_ref.extract(filename, tmp_dir)
    #                 file_path = pathlib.Path(tmp_dir).joinpath(filename)

    #                 if on_progress:
    #                     on_progress(int((i / total_files) * 80), f"Procesando {filename}...")

    #                 # Creamos una caracterización individual (reutilizando la lógica existente)
    #                 factlabel = await cls.from_path(file_path, provider)
    #                 await factlabel.generate()
    #                 individual_results.append(factlabel.to_json())

    async def generate(self, model: Any):
        self._progress_percentage = 20
        await self._notify(ProgressSignal(status="running", message="Computing metadata...", percentage=self._progress_percentage))
        try:
            self.metadata = await self.provider.compute_metadata(model)
        except Exception as e:
            await self._notify(ProgressSignal(status="error", message=f"Error computing metadata: {str(e)}", percentage=self._progress_percentage))
            raise MetricComputationError(f"Error computing metadata: {str(e)}")

        self._progress_percentage = 40
        await self._notify(ProgressSignal(status="running", message="Computing structural metrics...", percentage=self._progress_percentage))
        try:
            self.structural_metrics = await self.provider.compute_structural_metrics(model)
        except Exception as e:
            await self._notify(ProgressSignal(status="error", message=f"Error computing structural metrics: {str(e)}", percentage=self._progress_percentage))
            raise MetricComputationError(f"Error computing structural metrics: {str(e)}")

        self._progress_percentage = 60
        await self._notify(ProgressSignal(status="running", message="Computing semantic metrics...", percentage=self._progress_percentage))
        try:
            self.semantic_metrics = await self.provider.compute_semantic_metrics(model)
        except Exception as e:
            await self._notify(ProgressSignal(status="error", message=f"Error computing semantic metrics: {str(e)}", percentage=self._progress_percentage))
            raise MetricComputationError(f"Error computing semantic metrics: {str(e)}")

        await self._notify(ProgressSignal(status="done", message="FactLabel generation completed.", percentage=100))

    def to_dict(self) -> dict[str, Any]:
        return {
            'metadata': [prop.to_dict() for prop in self.metadata],
            'structural_metrics': [prop.to_dict() for prop in self.structural_metrics],
            'semantic_metrics': [prop.to_dict() for prop in self.semantic_metrics]
        }
    
    def to_json_str(self) -> str:
        return json.dumps(self.to_dict(), indent=4, ensure_ascii=False)

    def to_json_file(self, filepath: str) -> None:
        with open(filepath, 'w', encoding='utf-8') as file:
            json.dump(self.to_dict(), file, indent=4, ensure_ascii=False)

    def __str__(self) -> str:
        sections = {
            "METADATA": self.metadata,
            "STRUCTURAL METRICS": self.structural_metrics,
            "SEMANTIC METRICS": self.semantic_metrics
        }
        lines = []
        for title, props in sections.items():
            lines.append(f"{title}:")
            for prop in props:
                lines.append(str(prop))
            lines.append("")  # Add an empty line between sections
        return "\n".join(lines)

    async def _notify(self, signal: ProgressSignal) -> None:
        self.on_progress(signal)
        await asyncio.sleep(0)  # Yield control to allow UI updates in async contexts