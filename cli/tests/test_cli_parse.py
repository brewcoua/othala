"""How the CLI parses: exit code, stdout and stderr for a corpus of command lines.

The recorded side is fixtures/cli_parse.txt, and fixtures/completions/ for the
completion scripts. A change to parsing, help or error text shows as a
difference here; when it is intended, re-record with
`OTHALA_RECORD=1 uv run --locked python tests/run.py test_cli_parse` and read the
diff of the fixture before committing it.
"""

import ast
import os
import pprint
import unittest
from pathlib import Path
from typing import ClassVar

import _guard  # noqa: F401  (fails fast on a real HOME or real tools)
import inproc
from cli_contracts import CliContracts
from test_cli_tree import recorded_tree

from othala import __version__

FIXTURE = Path(__file__).resolve().parent / "fixtures/cli_parse.txt"
COMPLETIONS = Path(__file__).resolve().parent / "fixtures/completions"
RECORD = os.environ.get("OTHALA_RECORD") == "1"

# (argv, extra environment)
CASES: tuple[tuple[tuple[str, ...], dict[str, str]], ...] = tuple(
    (tuple(argv.split()), env)
    for argv, env in (
        # Global options before, between and after subcommands.
        ("-n link", {}),
        ("link -n", {}),
        ("link starship -n", {}),
        ("-n link starship -v", {}),
        ("-nv link", {}),
        ("--color=never link -n", {}),
        ("link --color never -n", {}),
        ("-q link -n", {}),
        ("link -n -q", {}),
        ("-v link -n -q", {}),
        ("--no-input link -n", {}),
        ("link -y -n", {}),
        ("unlink -n --all", {}),
        ("module -n add foot", {}),
        ("module add -n foot", {}),
        ("module rm foot -n", {}),
        # A wrapped command keeps every argument after it starts.
        ("snapshot -n echo hi", {}),
        ("snapshot -n -- -x", {}),
        ("snapshot -n echo --dry-run", {}),
        ("-n snapshot echo", {}),
        ("snapshot -nq echo a", {}),
        ("snapshot -n", {}),
        # help <topic> at every level.
        ("help", {}),
        ("help module", {}),
        ("help module add", {}),
        ("help nope", {}),
        ("module help", {}),
        ("module help add", {}),
        ("self help", {}),
        ("self help update", {}),
        ("txn help list", {}),
        ("repo help", {}),
        ("display help", {}),
        ("kde help capture", {}),
        ("assets help fetch", {}),
        ("wallpaper help rm", {}),
        # Bare groups: a default, or a missing subcommand.
        ("module", {}),
        ("mod", {}),
        ("wallpaper", {}),
        ("assets", {}),
        ("self", {}),
        ("repo", {}),
        ("txn", {}),
        ("display", {}),
        ("kde", {}),
        # Reading commands.
        ("root", {}),
        ("root --", {}),
        ("module list --json", {}),
        ("module show foot", {}),
        ("history --json", {}),
        ("txn list --json", {}),
        ("diff", {}),
        ("diff --json", {}),
        ("kde capture", {}),
        ("cd", {}),
        ("txn rollback x -n", {}),
        ("wallpaper remove x -n", {}),
        # Versions.
        ("--version", {}),
        ("-V", {}),
        ("module list --version", {}),
        ("txn list -V", {}),
        ("self version", {}),
        # Usage errors.
        ("theme", {}),
        ("-v -q root", {}),
        ("link -v -q", {}),
        ("setup --from nope", {}),
        ("setup --from modules --only themes", {}),
        ("bootstrap --only nope", {}),
        ("unlink --all starship", {}),
        ("self update --json", {}),
        ("completions", {}),
        ("completions nope", {}),
        ("sync bogus", {}),
        ("sync pkgs Bad!", {}),
        ("link Bad!", {}),
        ("wallpaper rm", {}),
        ("wallpaper rm ../x", {}),
        ("display primary", {}),
        ("txn show", {}),
        ("module show", {}),
        ("root extra", {}),
        ("root --bogus", {}),
        ("--bogus", {}),
        ("link --json", {}),
        ("--dry root", {}),
        ("--color", {}),
        ("--color nope root", {}),
        ("--color -n root", {}),
        # Environment defaults.
        ("root", {"OTHALA_COLOR": "bogus"}),
        ("--color never root", {"OTHALA_COLOR": "bogus"}),
        ("root", {"OTHALA_NO_INPUT": "maybe"}),
        ("root", {"OTHALA_NO_INPUT": "true"}),
    )
)


def _key(argv: tuple[str, ...], env: dict[str, str]) -> str:
    prefix = "".join(f"{k}={v} " for k, v in sorted(env.items()))
    return prefix + " ".join(argv)


def _run(argv: tuple[str, ...], env: dict[str, str]) -> tuple[int, str, str]:
    """Exit code, stdout and stderr, in a sandbox of its own, with its path scrubbed."""
    case = CliContracts()
    case.setUp()
    try:
        # Only the sandbox's stubs: no real package manager, even for `module add`.
        path = str(case.sandbox / "bin")
        result = inproc.run(
            argv, env={**case.env, "PATH": path, **env}, cwd=case.sandbox
        )
    finally:
        case.doCleanups()

    def scrub(text: str) -> str:
        return text.replace(str(case.sandbox), "<sandbox>").replace(
            __version__, "<version>"
        )

    return result.returncode, scrub(result.stdout), scrub(result.stderr)


@unittest.skipIf(os.geteuid() == 0, "the CLI refuses to run as root")
class CliParse(unittest.TestCase):
    recorded: ClassVar[dict[str, tuple[int, str, str]]] = {}
    seen: ClassVar[dict[str, tuple[int, str, str]]] = {}

    @classmethod
    def setUpClass(cls):
        if FIXTURE.is_file():
            cls.recorded = ast.literal_eval(FIXTURE.read_text())

    @classmethod
    def tearDownClass(cls):
        if RECORD:
            FIXTURE.write_text(pprint.pformat(cls.seen, width=100) + "\n")

    def _check(self, argv: tuple[str, ...], env: dict[str, str]) -> None:
        key = _key(argv, env)
        seen = self.seen[key] = _run(argv, env)
        if not RECORD:
            self.assertIn(key, self.recorded, "not recorded; run with OTHALA_RECORD=1")
            self.assertEqual(seen, self.recorded[key], key)

    def test_corpus(self):
        for argv, env in CASES:
            with self.subTest(_key(argv, env)):
                self._check(argv, env)

    def test_help_for_every_command(self):
        for path in recorded_tree():
            with self.subTest(" ".join(path)):
                self._check((*path, "--help"), {})

    def test_completion_scripts(self):
        for shell in ("bash", "elvish", "fish", "powershell", "zsh"):
            with self.subTest(shell):
                code, stdout, stderr = _run(("completions", shell), {})
                self.assertEqual(code, 0, stderr)
                fixture = COMPLETIONS / f"{shell}.txt"
                if RECORD:
                    fixture.parent.mkdir(exist_ok=True)
                    fixture.write_text(stdout)
                else:
                    self.assertEqual(stdout, fixture.read_text())


if __name__ == "__main__":
    unittest.main()
