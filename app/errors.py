"""Single error type for every tool failure. `code` is one of the four codes the assignment allows."""

CODES = {"forbidden", "not_found", "invalid_request", "needs_clarification"}


class ToolError(Exception):
    def __init__(self, code: str, message: str):
        assert code in CODES, code
        super().__init__(message)
        self.code, self.message = code, message
