from typing import Any, ClassVar, Generic, TypeVar

_T = TypeVar("_T")

class BaseModel:
    model_config: ClassVar[dict[str, Any]]
    __root__: Any

def Field(*args: Any, **kwargs: Any) -> Any: ...
def ConfigDict(**kwargs: Any) -> dict[str, Any]: ...

class RootModel(BaseModel, Generic[_T]):
    root: _T
