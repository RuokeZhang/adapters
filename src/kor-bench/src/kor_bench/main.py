#!/usr/bin/env python3
"""CLI entry point: fetch the pinned upstream data and generate Harbor task directories."""

from __future__ import annotations

import argparse
import hashlib
import logging
import sys
import tempfile
import urllib.request
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from kor_bench.adapter import KorBenchAdapter
else:
    from .adapter import KorBenchAdapter

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

UPSTREAM_COMMIT = "bb8194dff8e51e2e2247cf62aa9932c3d57d53d7"
UPSTREAM_RAW = f"https://raw.githubusercontent.com/KOR-Bench/KOR-Bench/{UPSTREAM_COMMIT}"

# Every upstream file the adapter reads, with its sha256 at the pinned commit.
PINNED_FILES = {
    "config/prompt/zero-shot.yaml": "4d35e8060aa66167b9d405e13024632df92d8b4ccfa0a0da710a0945b55f9d98",
    "data/cipher/rule.jsonl": "a37e7d581cba5563fb501e4593c0bedebbd1dde960c1b8df8c787f223373796c",
    "data/cipher/sample.jsonl": "071d99669c9650a900029d752cc77b233ced51772179cb279a0f10355781834c",
    "data/counterfactual/rule.jsonl": "085551b90bf65a6c5099083f770effd78aff062edfe395c0f052741bae60f1fd",
    "data/counterfactual/sample.jsonl": "111ff495b3ec7e01859c29fe546c57a80c0d7e744c684b34531e63fdae97687f",
    "data/logic/rule.jsonl": "dbd5799c9bc00a1cdfc65666e1c967b7b772391091fd82205dfcdc86d66bbef3",
    "data/logic/sample.jsonl": "7a68e511c2d33dff22bec59aab959c19726ad6b1a68304fdfd833b8c4a1990e4",
    "data/operation/rule.jsonl": "6deeb083bc1f015f137f1dc8aecc3098265e236c9e2bcbfc6c7bb79bfaac3b9f",
    "data/operation/sample.jsonl": "8c62c2f5da05aa7fe5582e1b75a1e930c3baf2ef05bce832e1aef64fbfda4aae",
    "data/puzzle/rule.jsonl": "6e4e21d8f59e61e366e423e4b9135dd23ff877a2f614f64d876fca5e20e88401",
    "data/puzzle/sample.jsonl": "6e6b7463c64788ff83d17ff2e898939c033c3c34e21426ba0330219459a2c12c",
}

DEFAULT_OUTPUT_DIR = Path("datasets/kor-bench")


def verify_file(path: Path, expected_sha256: str) -> None:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != expected_sha256:
        raise ValueError(f"{path} has sha256 {digest}, expected the pinned {expected_sha256}")


def download_source(destination: Path) -> Path:
    logger.info("Downloading upstream commit %s", UPSTREAM_COMMIT)
    for relative_path in PINNED_FILES:
        target = destination / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(f"{UPSTREAM_RAW}/{relative_path}") as response:
            target.write_bytes(response.read())
    return destination


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--limit", type=int, default=None, help="generate at most N tasks")
    parser.add_argument("--overwrite", action="store_true", help="replace existing task dirs")
    parser.add_argument(
        "--task-ids",
        nargs="+",
        default=None,
        help="generate only these task ids, e.g. cipher-001 or kor-bench/cipher-001",
    )
    parser.add_argument(
        "--split",
        choices=["full", "parity"],
        default="full",
        help="'parity' generates the documented parity subset",
    )
    parser.add_argument(
        "--source-dir",
        type=Path,
        default=None,
        help="use a local checkout of the upstream repository instead of downloading",
    )
    args = parser.parse_args()
    if args.limit is not None and args.limit <= 0:
        parser.error(f"--limit must be positive, got {args.limit}")

    def generate(source_dir: Path) -> int:
        for relative_path, expected_sha256 in PINNED_FILES.items():
            verify_file(source_dir / relative_path, expected_sha256)
        adapter = KorBenchAdapter(
            output_dir=args.output_dir,
            source_dir=source_dir,
            overwrite=args.overwrite,
            limit=args.limit,
            task_ids=args.task_ids,
            split=args.split,
        )
        return adapter.run()

    if args.source_dir is not None:
        written = generate(args.source_dir)
    else:
        with tempfile.TemporaryDirectory() as workdir:
            written = generate(download_source(Path(workdir)))

    print(f"Generated {written} task(s) in {args.output_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
