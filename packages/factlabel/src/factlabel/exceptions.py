class FactLabelError(Exception):
    """Base of the errors of this package. Their messages are for the user."""


class ModelReadError(FactLabelError):
    """The model could not be read or downloaded."""
