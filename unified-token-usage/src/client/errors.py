class ClientUsageError(Exception):
    """Base class for expected client-side usage synchronization failures."""


class AdapterError(ClientUsageError):
    """A local harness adapter could not discover or parse its convention data."""


class DataValidationError(ClientUsageError):
    """A local usage record does not satisfy the client normalization contract."""


class StoreError(ClientUsageError):
    """The client-side SQLite store could not be initialized or updated."""
