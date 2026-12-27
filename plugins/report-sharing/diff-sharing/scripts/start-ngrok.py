#!/usr/bin/env python3
from diff_report import run_cli, serve
run_cli(lambda: serve("diff-reports", git_project=True))
