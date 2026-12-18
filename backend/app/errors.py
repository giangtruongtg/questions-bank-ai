class AppError(Exception):
    """An expected application error with a stable API representation."""

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 500,
        details: list[dict] | None = None,
        options: list[dict] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or []
        self.options = options or []


class EmbeddingUnavailableError(AppError):
    def __init__(self) -> None:
        super().__init__(
            code="EMBEDDING_UNAVAILABLE",
            message="Dịch vụ tạo embedding hiện không khả dụng.",
            status_code=503,
        )
