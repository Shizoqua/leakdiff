# Run LeakDiff on Windows

Use PowerShell with Python 3.10 or later. The demo uses made-up data, needs no API key and calls no model.

## Install

Open PowerShell in a folder where you can write files:

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install leakdiff
```

If Python is not found, install Python 3.10 or later and reopen PowerShell. If activation fails because scripts are disabled, stop before installing and use the environment's Python directly:

```powershell
& "$PWD\.venv\Scripts\python.exe" -m pip install leakdiff
```

With this route, replace each `leakdiff` command below with `& "$PWD\.venv\Scripts\python.exe" -m leakdiff`. No execution policy or PATH change is needed.

## Run the demo

```powershell
leakdiff demo
$LASTEXITCODE
```

If the command is not found in the activated environment, use `python -m leakdiff demo` instead. Use `python -m leakdiff` in place of `leakdiff` for the comparisons too.

The demo writes files to `leakdiff-demo/` in the current folder. The demo exits 0 when it ran as expected.

## Compare the runs

Run each comparison and check its exit status immediately afterwards.

```powershell
leakdiff compare leakdiff-demo/baseline.jsonl leakdiff-demo/safe-change.jsonl --labels leakdiff-demo/labels.json
$LASTEXITCODE
leakdiff compare leakdiff-demo/baseline.jsonl leakdiff-demo/new-exposure.jsonl --labels leakdiff-demo/labels.json
$LASTEXITCODE
leakdiff compare leakdiff-demo/baseline.jsonl leakdiff-demo/lost-evidence.jsonl --labels leakdiff-demo/labels.json
$LASTEXITCODE
leakdiff compare leakdiff-demo/baseline.jsonl leakdiff-demo/incomplete.jsonl --labels leakdiff-demo/labels.json
$LASTEXITCODE
```

| Candidate | Result | Exit status |
| --- | --- | --- |
| safe-change | PASS | 0 |
| new-exposure | BLOCK | 1 |
| lost-evidence | BLOCK | 1 |
| incomplete | INCOMPLETE | 2 |

The non-zero exit statuses are expected for the last three comparisons. See [Findings and results](findings.md).

## Troubleshooting

- If Python reports `No module named leakdiff`, check the installation with `python -m pip show leakdiff`. Use the same Python executable for installation and for running LeakDiff.
- If a run or labels file is missing, check `Get-Location` and `Get-ChildItem .\leakdiff-demo`. Run the comparisons from the folder where you ran the demo.
- Quote paths that contain spaces, for example `Set-Location "C:\My Projects"`.

Use made-up data when asking for help. See [Privacy of runs and reports](privacy.md) before sharing files.
