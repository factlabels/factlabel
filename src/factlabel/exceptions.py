class FactLabelError(Exception):
    """Base exception for all errors related to FactLabel processing."""
    ...

class ProviderError(FactLabelError):
    """Base exception for all errors related to MetricProvider processing."""
    ...

class ModelLoadError(ProviderError):
    """Exception for errors related to model loading."""
    ...

class MetricComputationError(ProviderError):
    """Exception for errors related to metric computation."""
    ...