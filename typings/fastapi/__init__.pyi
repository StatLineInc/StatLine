# typings/fastapi/__init__.pyi
from collections.abc import Callable
from typing import Any, TypeVar

_T = TypeVar("_T")

class FastAPI:
    def __init__(self, *args: Any, **kwargs: Any) -> None: ...
    def get(
        self, path: str, *args: Any, **kwargs: Any
    ) -> Callable[[Callable[..., _T]], Callable[..., _T]]: ...
    def post(
        self, path: str, *args: Any, **kwargs: Any
    ) -> Callable[[Callable[..., _T]], Callable[..., _T]]: ...
    def include_router(
        self,
        router: Any,
        *,
        prefix: str | None = ...,
        tags: list[str] | None = ...,
        dependencies: Any | None = ...,
        responses: Any | None = ...,
        default_response_class: Any | None = ...,
        callbacks: Any | None = ...,
    ) -> None: ...

class HTTPException(Exception):
    def __init__(self, status_code: int, detail: Any = ...) -> None: ...
