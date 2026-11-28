"""Internal tool exception; public error values come from the shared module."""
from common.error_codes import E01, E02, E03, E04
ERROR_CODES = frozenset((E01, E02, E03, E04))

class ToolFailure(Exception):
    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code
