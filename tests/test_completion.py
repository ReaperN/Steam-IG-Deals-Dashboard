"""Tests for the optional PowerShell argument completer."""

import contextlib
import io
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from steam_deal_dashboard import cli

ROOT = Path(__file__).resolve().parents[1]
PWSH = shutil.which("pwsh")


@unittest.skipUnless(PWSH, "PowerShell 7 is not installed")
class PowerShellCompletionTests(unittest.TestCase):
    def test_completes_only_this_project_script_and_tracks_cli_options(self) -> None:
        command = r"""
        . ./scripts/completion.ps1
        $completionType = [System.Management.Automation.CommandCompletion]
        $result = foreach ($line in @(
            'python main.py --',
            'python .\\main.py --no',
            'python show_csv.py --'
        )) {
            $completion = $completionType::CompleteInput(
                $line, $line.Length, $null
            )
            $matches = @($completion.CompletionMatches |
                ForEach-Object { $_.CompletionText })
            ,$matches
        }
        ConvertTo-Json -InputObject @($result) -Compress
        """
        result = subprocess.run(
            [str(PWSH), "-NoProfile", "-NonInteractive", "-Command", command],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        completions: list[list[str]] = json.loads(result.stdout)

        help_output = io.StringIO()
        with contextlib.redirect_stdout(help_output), self.assertRaises(SystemExit):
            cli.main(["--help"])
        options = set(re.findall(r"--[a-z][a-z-]+", help_output.getvalue()))
        self.assertEqual(set(completions[0]), options)
        self.assertEqual(completions[1], ["--no-gui"])
        self.assertEqual(completions[2], [])
