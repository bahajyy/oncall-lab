"""Check requests and responses against the OpenAPI contracts in contracts/openapi/.

Used by tests only: services do not load the contracts at runtime.
"""

import json
from functools import cache
from pathlib import Path

from openapi_core import OpenAPI
from openapi_core.testing import MockRequest, MockResponse

SPEC_DIR = Path(__file__).resolve().parents[2] / "openapi"
BASE_URL = "http://contract.test"


class ContractError(Exception):
    pass


@cache
def load_spec(name: str) -> OpenAPI:
    return OpenAPI.from_file_path(str(SPEC_DIR / f"{name}.yaml"))


def _request(method: str, path: str, body: dict | None) -> MockRequest:
    data = None if body is None else json.dumps(body).encode()
    return MockRequest(BASE_URL, method.lower(), path, data=data, content_type="application/json")


def validate_request(name: str, method: str, path: str, body: dict | None) -> None:
    try:
        load_spec(name).validate_request(_request(method, path, body))
    except Exception as e:
        raise ContractError(f"{name} {method} {path}: {e!r} {e.__cause__!r}") from e


def validate_response(name: str, method: str, path: str, status: int, body: dict | list | None) -> None:
    response = MockResponse(
        b"" if body is None else json.dumps(body).encode(),
        status_code=status,
        content_type="application/json",
    )
    try:
        load_spec(name).validate_response(_request(method, path, None), response)
    except Exception as e:
        raise ContractError(f"{name} {method} {path} {status}: {e!r} {e.__cause__!r}") from e
