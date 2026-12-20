class UnifiedTokenUsageError(Exception):
    """Base error for expected failures in this application."""


class AdapterRegistryError(UnifiedTokenUsageError):
    """An adapter could not be discovered, validated, or resolved."""


class InputFileError(UnifiedTokenUsageError):
    """An input file could not be read."""


class DataValidationError(UnifiedTokenUsageError):
    """An input file does not conform to its selected adapter format."""


class StoreError(UnifiedTokenUsageError):
    """The persistent usage store could not be initialized or updated."""
