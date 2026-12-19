"""Grade a submitted keystroke sequence by replaying it in a fresh editor session.

Copied into every generated task's `tests/` directory. It is never present in the container
during the agent's run: the ground-truth files it reads live beside it under `/tests`, which
the harness mounts only for verification.

The replay matches the upstream verifier: the same editor flags, the same vimrc, keystrokes
delivered through `feedkeys(..., "t")`, and the result compared by sha256 against the
normalized target text.
"""

import hashlib
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from keystrokes import escape_for_feedkeys, first_non_empty_line, normalize_text, tokenize

TESTS_DIR = pathlib.Path(__file__).resolve().parent
REWARD_PATH = pathlib.Path("/logs/verifier/reward.txt")
REPORT_PATH = pathlib.Path("/logs/verifier/grading_report.json")
SUBMISSION_PATH = pathlib.Path("/workspace/solution.keys")
REPLAY_TIMEOUT_SEC = 10


def sha256_checksum(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def replay(input_text, keystroke_tokens, vimrc_path=None):
    """Run the editor over a pristine copy of the starting text and return the saved result."""
    if vimrc_path is None:
        vimrc_path = TESTS_DIR / "grading.vimrc"
    if not pathlib.Path(vimrc_path).is_file():
        # Without it vim falls back to its own defaults, which silently changes grading.
        raise FileNotFoundError(f"grading vimrc not found at {vimrc_path}")
    with tempfile.TemporaryDirectory() as workdir:
        buffer_path = pathlib.Path(workdir) / "input.txt"
        buffer_path.write_text(input_text)
        command = [
            "vim",
            "-Z",
            "-n",
            "--noplugin",
            "-i", "NONE",
            "+0",
            "-u", str(vimrc_path),
            "-U", "NONE",
            '+call feedkeys("{}", "t")'.format(escape_for_feedkeys(keystroke_tokens)),
            "--nofork",
            str(buffer_path),
        ]
        status = "replayed"
        try:
            completed = subprocess.run(command, capture_output=True, timeout=REPLAY_TIMEOUT_SEC)
            if completed.returncode != 0:
                status = f"editor_exit_{completed.returncode}"
        except subprocess.TimeoutExpired:
            status = "replay_timeout"
        return buffer_path.read_text(errors="replace"), status


def write_outcome(reward, report):
    REWARD_PATH.parent.mkdir(parents=True, exist_ok=True)
    REWARD_PATH.write_text(f"{reward}\n")
    REPORT_PATH.write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


def main():
    expected_output = normalize_text((TESTS_DIR / "expected_output.txt").read_text())
    starting_text = normalize_text((TESTS_DIR / "starting_input.txt").read_text())
    max_keystrokes = len(expected_output)

    if not shutil.which("vim"):
        write_outcome(0, {"outcome": "editor_missing", "max_keystrokes": max_keystrokes})
        return 1

    if not SUBMISSION_PATH.is_file():
        write_outcome(0, {"outcome": "no_submission", "max_keystrokes": max_keystrokes})
        return 1

    submitted = first_non_empty_line(SUBMISSION_PATH.read_text(errors="replace"))
    if not submitted:
        write_outcome(0, {"outcome": "empty_submission", "max_keystrokes": max_keystrokes})
        return 1

    keystroke_tokens = tokenize(submitted)
    report = {
        "keystroke_count": len(keystroke_tokens),
        "max_keystrokes": max_keystrokes,
    }

    if len(keystroke_tokens) > max_keystrokes:
        report["outcome"] = "over_keystroke_limit"
        write_outcome(0, report)
        return 1

    produced, status = replay(starting_text, keystroke_tokens)
    report["replay_status"] = status
    # Upstream checksums the saved file exactly as written, without re-normalizing it.
    matched = sha256_checksum(produced) == sha256_checksum(expected_output)
    report["outcome"] = "solved" if matched else "wrong_output"
    write_outcome(1 if matched else 0, report)
    return 0 if matched else 1


if __name__ == "__main__":
    sys.exit(main())
