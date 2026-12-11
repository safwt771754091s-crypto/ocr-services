"""Run one model in a separate process and return its reading.

`TESSDATA_PREFIX` is read once per process, so two models measured in one
process both report the first model. Every reading therefore happens in a child
process, and the parent never imports the engine.

The child is this same file, invoked with a model directory. It prints one JSON
object on stdout and nothing else, so a warning on stderr cannot corrupt the
payload.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

# A fixed environment, not an inherited one: an inherited `TESSDATA_PREFIX` is
# exactly the contamination this module exists to prevent.
_CHILD_ENV = {
    "PATH": "/usr/local/bin:/usr/bin:/bin",
    "APP_ENV": "test",
    "HOME": "/root",
}


@dataclass(frozen=True)
class Reading:
    """One model's output over the whole fixture set."""

    model: str
    tessdata: str
    readings: dict[str, str]
    references: dict[str, str]
    seconds_per_page: float

    def text(self, fixture: str) -> str:
        return self.readings[fixture]


def _child(tessdata: str) -> None:
    """Read every fixture with the model at `tessdata`. Runs in a child process."""
    sys.path.insert(0, str(REPO_ROOT))

    # The argument is authoritative. Setting it here means the child is correct
    # even when it is invoked by hand, and it cannot silently fall back to the
    # installed model while the parent believes it measured another one.
    os.environ["TESSDATA_PREFIX"] = tessdata

    from app.schemas.ocr import ProcessingOptions
    from app.vision import engine, pipeline
    from app.vision.validation import validate_upload
    from tests import fixtures

    info = engine.engine_info()
    if not info.available:
        raise SystemExit(f"engine unavailable: {info.error}")

    languages = engine.normalise_languages("ara+eng")
    images = {name: fixtures.render(fixtures.fixture(name)) for name in fixtures.FIXTURES}

    started = time.perf_counter()
    readings = {}
    for name, image in images.items():
        pages, _ = pipeline.process_upload(
            validate_upload(image), languages, ProcessingOptions()
        )
        readings[name] = pages[0].text
    elapsed = time.perf_counter() - started

    print(
        json.dumps(
            {
                "tessdata": str(engine._tessdata_dir()),
                "seconds_per_page": round(elapsed / max(len(images), 1), 4),
                "readings": readings,
                "references": {
                    name: fixtures.fixture(name).text for name in fixtures.FIXTURES
                },
            },
            ensure_ascii=False,
        )
    )


def read_with(model: str, tessdata: str, timeout: int = 900) -> Reading:
    """Read every fixture with `model` installed at `tessdata`, in a child process."""
    completed = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), "--child", tessdata],
        capture_output=True,
        text=True,
        timeout=timeout,
        env={**_CHILD_ENV, "TESSDATA_PREFIX": tessdata},
        cwd=str(REPO_ROOT),
    )
    if completed.returncode != 0:
        raise RuntimeError(
            f"{model} child failed ({completed.returncode}): {completed.stderr[-2000:]}"
        )
    payload = json.loads(completed.stdout)
    if payload["tessdata"] != tessdata:
        raise RuntimeError(
            f"{model} read with {payload['tessdata']}, not {tessdata}: "
            "the child inherited a different model"
        )
    return Reading(
        model=model,
        tessdata=payload["tessdata"],
        readings=payload["readings"],
        references=payload["references"],
        seconds_per_page=payload["seconds_per_page"],
    )


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--child":
        _child(sys.argv[2])
    else:
        raise SystemExit("usage: model_runner.py --child <tessdata-dir>")
