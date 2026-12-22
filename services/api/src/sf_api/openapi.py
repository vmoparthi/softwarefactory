"""Prints the API description, which the Console's types are made from."""

import json
from typing import cast

from sf_api.app import create_app
from sf_api.models import Factory


def describe() -> str:
    app = create_app(cast(Factory, None), key="unused", hosts=["*"])  # nothing is called
    return json.dumps(app.openapi(), indent=2) + "\n"


if __name__ == "__main__":
    print(describe(), end="")
