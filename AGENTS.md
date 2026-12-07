# Agent instructions

- Use the existing checkout and the repository's uv and npm lockfiles.
- Before writing generated Python, call `scan_python_snippet` on the proposed code.
- After editing Python, call `scan_python_file` on affected files. Use
  `explain_and_remediate_rule` for findings and rerun checks after fixes.
- Before committing Python or dependency changes, call `scan_python_project`
  or run `sh scripts/check-python-security.sh` with the prepared tools and database.
- See [offline Python security](docs/python-security.md) for setup and MCP registration.
