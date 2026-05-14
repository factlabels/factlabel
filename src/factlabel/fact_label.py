import json
import asyncio
from abc import ABC, abstractmethod
from typing import Any, Callable, Generic, Optional, TypeVar
import pathlib
import urllib.request
import tempfile

from .properties import PropertyEntry, ModelCatalog
from .utils import ProgressSignal, noop_progress
from .exceptions import ModelLoadError, MetricComputationError


T = TypeVar('T')


class MetricProvider(Generic[T], ABC):

    def __init__(self, on_progress: Optional[Callable[[ProgressSignal], None]] = None) -> None:
        self.on_progress = on_progress or noop_progress
    
    @property
    @abstractmethod
    def catalog(self) -> ModelCatalog:
        """Return the catalog of properties supported by this provider."""
        ...
    
    @abstractmethod
    async def load_model(self, model_path: str) -> T:
        """Read the model from the given path."""
        ...

    @abstractmethod
    async def compute_metadata(self, model: T) -> list[PropertyEntry]:
        """Compute metadata for the given model."""
        ...

    @abstractmethod
    async def compute_structural_metrics(self, model: T) -> list[PropertyEntry]:
        """Compute structural metrics for the given model."""
        ...

    @abstractmethod
    async def compute_semantic_metrics(self, model: T) -> list[PropertyEntry]:
        """Compute semantic metrics for the given model."""
        ...


class FactLabel:

    def __init__(self, provider: 'MetricsProvider', on_progress: Optional[Callable[[ProgressSignal], None]] = None) -> None:
        self.provider: 'MetricsProvider' = provider
        self.on_progress: Callable[[ProgressSignal], None] = on_progress or noop_progress
        self._progress_percentage: int = 0

        self.metadata: list[PropertyEntry] = []
        self.structural_metrics: list[PropertyEntry] = []
        self.semantic_metrics: list[PropertyEntry] = []

    async def load_model(self, model_path: str) -> Any:
        await self._notify(ProgressSignal(status="running", message="Loading model...", percentage=self._progress_percentage))
        try:
            model = await self.provider.load_model(model_path)
        except Exception as e:
            await self._notify(ProgressSignal(status="error", message=f"Error loading model: {str(e)}", percentage=self._progress_percentage))
            raise ModelLoadError(f"Error loading model {model_path}: {str(e)}")
        return model
    
    @classmethod
    def from_path(cls, path: str, provider: 'MetricsProvider') -> 'FactLabel':
        return asyncio.run(FactLabel.from_path_async(path, provider))

    @classmethod
    async def from_path_async(cls, path: str, provider: 'MetricsProvider', on_progress: Optional[Callable[[ProgressSignal], None]] = None) -> 'FactLabel':
        fact_label = cls(provider, on_progress)
        await fact_label._notify(ProgressSignal(status="starting", message="Initializing fact label...", percentage=0))
        fact_label._progress_percentage = 10
        model = await fact_label.load_model(path)
        await fact_label.generate(model)
        return fact_label

    @classmethod
    def from_url(cls, url: str, provider: 'MetricsProvider') -> 'FactLabel':
        return asyncio.run(FactLabel.from_url_async(url, provider))
    
    @classmethod
    async def from_url_async(cls, url: str, provider: 'MetricsProvider', on_progress: Optional[Callable[[ProgressSignal], None]] = None) -> 'FactLabel':
        fact_label = cls(provider, on_progress)
        
        await fact_label._notify(ProgressSignal(status="starting", message="Initializing fact label...", percentage=0))

        await fact_label._notify(ProgressSignal(
            status="running", 
            message="Downloading model from URL...", 
            percentage=5
        ))

        loop = asyncio.get_running_loop()
        suffix = pathlib.Path(url).suffix or '.uvl'
        
        try:
            # 1. Ejecutamos la descarga bloqueante en un hilo (executor)
            # Esto evita que la descarga "congele" el resto de tu app asíncrona
            def download_file():
                with urllib.request.urlopen(url) as response:
                    return response.read()

            content = await loop.run_in_executor(None, download_file)

            # 2. Guardamos en archivo temporal
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp_file:
                tmp_file.write(content)
                temp_path = tmp_file.name

            # 3. Procesamos el modelo
            fact_label._progress_percentage = 10
            model = await fact_label.load_model(temp_path)
            await fact_label.generate(model)

            # 4. Limpieza del temporal
            pathlib.Path(temp_path).unlink(missing_ok=True)
            
            return fact_label

        except Exception as e:
            await fact_label._notify(ProgressSignal(
                status="error", 
                message=f"Network error: {str(e)}", 
                percentage=0
            ))
            raise
    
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
        steps = [
            ("Computing metadata...", self.provider.compute_metadata, 'metadata', 20),
            ("Computing structural metrics...", self.provider.compute_structural_metrics, 'structural_metrics', 40),
            ("Computing semantic metrics...", self.provider.compute_semantic_metrics, 'semantic_metrics', 60)
        ]

        for msg, func, attr, perc in steps:
            self._progress_percentage = perc
            await self._notify(ProgressSignal(status="running", message=msg, percentage=perc))
            try:
                setattr(self, attr, await func(model))
            except Exception as e:
                await self._notify(ProgressSignal(status="error", message=f"Error in {attr}: {str(e)}", percentage=perc))
                raise MetricComputationError(f"Error in {attr}: {str(e)}")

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
        return "\n".join([f"{t}:\n" + "\n".join(str(p) for p in props) for t, props in sections.items() if props])

    async def _notify(self, signal: ProgressSignal) -> None:
        self.on_progress(signal)
        await asyncio.sleep(0)  # Yield control to allow UI updates in async contexts