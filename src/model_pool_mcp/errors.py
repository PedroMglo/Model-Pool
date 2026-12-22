"""Shared error contract without loading request schemas in isolated workers."""


class PoolError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class EmptyOCR(PoolError):
    """The OCR subprocess completed successfully without returning any text."""

    def __init__(self):
        super().__init__("empty_result", "No text recognized")


class ClaimTokenLimit(PoolError):
    """Local tokenizer rejected one or more pairs before constructing the model."""

    def __init__(self, indices):
        super().__init__("token_limit", "Claim pair token limit exceeded")
        self.indices = indices
