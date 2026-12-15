# Examples

| File | Purpose |
| --- | --- |
| `scope.txt` | Scope file syntax for `reconx scans init --scope-file`. Edit the domain before use. |
| `tools.example.yaml` | Copy of the tool config with comments, for custom binary paths. |
| `sanitized-report.md` | Example Markdown report from the offline demo. Synthetic data and shortened workspace paths. |

Environment values are shown in [`../.env.example`](../.env.example).

## Offline demo

```bash
python run.py demo
```

This runs the full pipeline in a temporary workspace with fixture tools. It sends
**no network traffic** and the discovered data is **synthetic**. Use it to check the
installation, the graphs and the report output. Keep the workspace with
`reconx demo --workspace /tmp/reconx-demo` if you want to inspect the generated reports;
see `sanitized-report.md` for an example output.

## First real scan

```bash
reconx scans init example.org --scope-file examples/scope.txt --note "PROGRAM-1234"
reconx scans start <scan-id>
```

Replace `example.org` with a target you are authorized to test, and edit the scope file
first. `example.com`, `example.org` and `example.net` are reserved documentation domains;
they still resolve to real hosts if you send traffic to them.
