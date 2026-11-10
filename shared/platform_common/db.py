import os
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterator


@dataclass(frozen=True)
class DatabaseConfig:
    component: str
    url: str

    @classmethod
    def from_environment(cls, component: str) -> "DatabaseConfig":
        name = f"{component.upper()}_DATABASE_URL"
        value = os.getenv(name)
        if not value:
            raise ValueError(f"Required environment variable {name} is missing")
        return cls(component, value)


@contextmanager
def transaction(connection: object) -> Iterator[object]:
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
