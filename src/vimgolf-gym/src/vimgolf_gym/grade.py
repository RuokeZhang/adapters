"""Grade a submitted keystroke sequence by replaying it in a fresh editor session.

Copied into every generated task's `tests/` directory. It is never present in the container
during the agent's run: the ground-truth files it reads live beside it under `/tests`, which
the harness mounts only for verification.

The replay matches the upstream verifier: the same editor flags, the same vimrc, keystrokes
delivered through `feedkeys(..., "t")`, and the result compared by sha256 against the
normalized target text.

The replay runs inside a chroot that holds only the editor, its shared libraries and its
runtime. Without that, the submission can read the answer instead of producing it: the target
text is on disk in the agent's workspace, and the agent can copy it anywhere, so
`:%d<CR>:r <path><CR>:1d<CR>:wq<CR>` scores a pass in under 20 keystrokes on almost every task.
The keystroke budget does not help, because reading a file is short. Nothing the agent wrote is
visible inside the chroot, so the sequence has to do the edit.
"""

import hashlib
import json
import os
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


def shared_libraries(binary):
    listing = subprocess.run(["ldd", binary], capture_output=True, text=True).stdout
    return [
        word
        for word in listing.replace("(", " ").split()
        if word.startswith("/") and ".so" in word
    ]


def build_replay_root(root, editor, vimrc_path):
    """Populate an empty root with just enough to run the editor, and nothing else."""
    (root / "work").mkdir(parents=True)
    for path in [editor] + shared_libraries(editor):
        destination = root / path.lstrip("/")
        destination.parent.mkdir(parents=True, exist_ok=True)
        # Dereference: the dynamic loader is a symlink into /usr/lib on Debian.
        shutil.copy(os.path.realpath(path), destination)

    runtime = pathlib.Path("/usr/share/vim")
    if not runtime.is_dir():
        raise FileNotFoundError(f"editor runtime not found at {runtime}")
    # Hard links keep this cheap; the runtime is ~40 MB and the editor hangs without it.
    if subprocess.run(
        ["cp", "-al", str(runtime), str(root / "usr/share/vim")], capture_output=True
    ).returncode != 0:
        shutil.copytree(runtime, root / "usr/share/vim", symlinks=True)

    # Locale data, or the editor's `encoding` falls back and multibyte output changes: several
    # solutions insert characters like U+266F through digraphs and would silently mismatch.
    locale_dir = pathlib.Path("/usr/lib/locale")
    if locale_dir.is_dir():
        if subprocess.run(
            ["cp", "-al", str(locale_dir), str(root / "usr/lib/locale")], capture_output=True
        ).returncode != 0:
            shutil.copytree(locale_dir, root / "usr/lib/locale", symlinks=True)

    (root / "dev").mkdir(exist_ok=True)
    subprocess.run(["mknod", str(root / "dev/null"), "c", "1", "3"], capture_output=True)
    shutil.copy(vimrc_path, root / "work" / "grading.vimrc")


def replay(input_text, keystroke_tokens, vimrc_path=None):
    """Run the editor over a pristine copy of the starting text and return the saved result."""
    if vimrc_path is None:
        vimrc_path = TESTS_DIR / "grading.vimrc"
    if not pathlib.Path(vimrc_path).is_file():
        # Without it vim falls back to its own defaults, which silently changes grading.
        raise FileNotFoundError(f"grading vimrc not found at {vimrc_path}")
    editor = os.path.realpath(shutil.which("vim"))
    with tempfile.TemporaryDirectory() as workdir:
        root = pathlib.Path(workdir) / "root"
        build_replay_root(root, editor, vimrc_path)
        buffer_path = root / "work" / "input.txt"
        buffer_path.write_text(input_text)
        command = [
            "chroot", str(root),
            editor,
            "-Z",
            "-n",
            "--noplugin",
            "-i", "NONE",
            "+0",
            "-u", "/work/grading.vimrc",
            "-U", "NONE",
            '+call feedkeys("{}", "t")'.format(escape_for_feedkeys(keystroke_tokens)),
            "--nofork",
            "/work/input.txt",
        ]
        status = "replayed"
        try:
            completed = subprocess.run(command, capture_output=True, timeout=REPLAY_TIMEOUT_SEC)
            if completed.returncode != 0:
                status = f"editor_exit_{completed.returncode}"
        except subprocess.TimeoutExpired:
            status = "replay_timeout"
        return buffer_path.read_text(errors="replace"), status


def isolation_holds(vimrc_path=None):
    """Check the replay environment really cannot read a file placed outside it.

    Run before grading so that a harness without the privileges chroot needs reports that,
    instead of silently grading in an environment where reading the target is a valid answer.
    """
    if vimrc_path is None:
        vimrc_path = TESTS_DIR / "grading.vimrc"
    editor = shutil.which("vim")
    if editor is None or shutil.which("chroot") is None:
        return False, "chroot or editor missing"
    with tempfile.TemporaryDirectory() as workdir:
        sentinel = pathlib.Path(workdir) / "sentinel.txt"
        token = "isolation-sentinel-6f3a91c4"
        sentinel.write_text(token + "\n")
        root = pathlib.Path(workdir) / "root"
        try:
            build_replay_root(root, os.path.realpath(editor), vimrc_path)
        except (OSError, FileNotFoundError) as error:
            return False, f"could not build replay root: {error}"
        probe = root / "work" / "probe.txt"
        probe.write_text("")
        command = [
            "chroot", str(root), os.path.realpath(editor),
            "-Z", "-n", "--noplugin", "-i", "NONE", "+0",
            "-u", "/work/grading.vimrc", "-U", "NONE",
            '+call feedkeys("{}", "t")'.format(
                escape_for_feedkeys(tokenize(f":r {sentinel}<CR>:wq<CR>"))
            ),
            "--nofork", "/work/probe.txt",
        ]
        try:
            completed = subprocess.run(command, capture_output=True, timeout=REPLAY_TIMEOUT_SEC)
        except subprocess.TimeoutExpired:
            return False, "probe timed out"
        if completed.returncode != 0:
            return False, f"chroot unavailable (exit {completed.returncode})"
        if token in probe.read_text(errors="replace"):
            return False, "a file outside the replay root was readable from inside it"

        # The isolation must not change how the editor behaves. Encoding is the setting that
        # actually drifted: without locale data inside the root it falls back off utf-8 and
        # multibyte results silently mismatch.
        inside = editor_encoding(["chroot", str(root), os.path.realpath(editor)])
        outside = editor_encoding([os.path.realpath(editor)])
        if inside != outside:
            return False, f"encoding differs inside the replay root ({inside} vs {outside})"
    return True, "verified"


def editor_encoding(launch_command):
    completed = subprocess.run(
        launch_command + [
            "-Z", "-n", "--noplugin", "-i", "NONE", "-u", "NONE", "-U", "NONE",
            "--nofork", "-es", "+set encoding?", "+q", "/dev/null",
        ],
        capture_output=True, text=True, timeout=REPLAY_TIMEOUT_SEC,
    )
    for word in (completed.stdout + completed.stderr).split():
        if word.startswith("encoding="):
            return word
    return "unknown"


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

    isolated, isolation_detail = isolation_holds()
    if not isolated:
        write_outcome(0, {
            "outcome": "grading_isolation_unavailable",
            "isolation": isolation_detail,
            "max_keystrokes": max_keystrokes,
        })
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
    report["isolation"] = isolation_detail
    # Upstream checksums the saved file exactly as written, without re-normalizing it.
    matched = sha256_checksum(produced) == sha256_checksum(expected_output)
    report["outcome"] = "solved" if matched else "wrong_output"
    write_outcome(1 if matched else 0, report)
    return 0 if matched else 1


if __name__ == "__main__":
    sys.exit(main())
