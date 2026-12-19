#!/usr/bin/env python3
"""Self-tests for the keystroke helpers and the replay step of the grader.

Needs `vim` on PATH for the replay tests. Run from this directory:

    python3 -m unittest test_grading -v
"""

import pathlib
import shutil
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / "src"))

from vimgolf_gym.grade import replay, sha256_checksum
from vimgolf_gym.keystrokes import first_non_empty_line, normalize_text, tokenize

HAS_VIM = shutil.which("vim") is not None
GRADING_VIMRC = (
    pathlib.Path(__file__).resolve().parent
    / "src" / "vimgolf_gym" / "task-template" / "tests" / "grading.vimrc"
)


class TokenizeTest(unittest.TestCase):
    def test_plain_characters_are_one_keystroke_each(self):
        self.assertEqual(tokenize("abc"), ["a", "b", "c"])

    def test_special_keys_are_single_keystrokes(self):
        self.assertEqual(tokenize("i<Esc>:wq<CR>"), ["i", "<Esc>", ":", "w", "q", "<CR>"])

    def test_special_key_matching_is_case_insensitive(self):
        self.assertEqual(tokenize("<esc><ESC>"), ["<esc>", "<ESC>"])

    def test_unknown_angle_bracket_text_is_not_collapsed(self):
        self.assertEqual(tokenize("<zz>"), ["<", "z", "z", ">"])

    def test_shortest_match_wins(self):
        # "<c-a>" is a key; the trailing ">" is an ordinary character.
        self.assertEqual(tokenize("<C-a>>"), ["<C-a>", ">"])


class TextHelperTest(unittest.TestCase):
    def test_normalize_converts_line_endings_and_adds_trailing_newline(self):
        self.assertEqual(normalize_text("a\r\nb\rc"), "a\nb\nc\n")

    def test_normalize_leaves_normalized_text_alone(self):
        self.assertEqual(normalize_text("a\n"), "a\n")

    def test_first_non_empty_line_skips_blank_lines(self):
        self.assertEqual(first_non_empty_line("\n   \nikeys<Esc>\nignored\n"), "ikeys<Esc>")

    def test_first_non_empty_line_of_blank_text_is_empty(self):
        self.assertEqual(first_non_empty_line("\n  \n"), "")


@unittest.skipUnless(HAS_VIM, "vim is not installed")
class ReplayTest(unittest.TestCase):
    starting_text = "alpha\nbravo\ncharlie\n"

    def test_correct_keystrokes_reproduce_the_target(self):
        target = "alpha\ncharlie\n"
        produced, status = replay(self.starting_text, tokenize("jdd:wq<CR>"), GRADING_VIMRC)
        self.assertEqual(status, "replayed")
        self.assertEqual(sha256_checksum(produced), sha256_checksum(target))

    def test_wrong_keystrokes_do_not_reproduce_the_target(self):
        """Negative control: without it, a replay that silently does nothing would look like a pass."""
        target = "alpha\ncharlie\n"
        produced, _ = replay(self.starting_text, tokenize("jdw:wq<CR>"), GRADING_VIMRC)
        self.assertNotEqual(sha256_checksum(produced), sha256_checksum(target))

    def test_keystrokes_that_never_save_leave_the_file_untouched(self):
        produced, _ = replay(self.starting_text, tokenize("jdd:q!<CR>"), GRADING_VIMRC)
        self.assertEqual(produced, self.starting_text)


if __name__ == "__main__":
    unittest.main()
