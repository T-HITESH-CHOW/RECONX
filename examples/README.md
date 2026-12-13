# Examples

| File | Purpose |
| --- | --- |
| `scope.txt` | Scope file syntax for `reconx scans init --scope-file`. Edit the domain before use. |
| `tools.example.yaml` | Copy of the tool config with comments, for custom binary paths. |
| `env.example` | The same values as `../.env.example`, for quick reference. |

## Offline demo

```bash
python run.py demo
```

This runs the full pipeline in a temporary workspace with fixture tools. It sends
**no network traffic** and the discovered data is **synthetic**. Use it to check the
installation, the graphs and the report output.

## First real scan

```bash
reconx scans init example.org --scope-file examples/scope.txt --note "PROGRAM-1234"
reconx scans start <scan-id>
```

Replace `example.org` with a target you are authorized to test, and edit the scope file
first. Only `example.com`, `example.org` and `example.net` are reserved for documentation.
