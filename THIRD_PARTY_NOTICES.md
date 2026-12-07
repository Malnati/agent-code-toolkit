# Third-party notices

The MIT license in LICENSE covers the original toolkit code. It does not
relicense dependencies. No third-party source or binaries are vendored here.
Package managers and upstream distributions retain their own license notices.

| Dependency | Upstream | License information |
| --- | --- | --- |
| Tree-sitter and Python/TypeScript grammars | https://github.com/tree-sitter | MIT; see package distributions |
| TypeScript | https://github.com/microsoft/TypeScript | Apache-2.0 |
| Node.js type definitions | https://github.com/DefinitelyTyped/DefinitelyTyped | MIT |
| ast-grep | https://github.com/ast-grep/ast-grep | MIT |
| ast-grep-mcp | https://github.com/ast-grep/ast-grep-mcp | MIT |
| serena | https://github.com/oraios/serena | GPL-3.0-or-later |
| ls-lint | https://github.com/loeffel-io/ls-lint | MIT |
| ruff | https://github.com/astral-sh/ruff | MIT |
| basedpyright | https://github.com/DetachHead/basedpyright | MIT and upstream notices |

| MCP Python SDK | https://github.com/modelcontextprotocol/python-sdk | MIT |
| Bandit | https://github.com/PyCQA/bandit | Apache-2.0 |
| detect-secrets | https://github.com/Yelp/detect-secrets | Apache-2.0 |
| Trivy | https://github.com/aquasecurity/trivy | Apache-2.0 |
| packaging | https://github.com/pypa/packaging | Apache-2.0 or BSD-2-Clause |
| pytest (tests) | https://github.com/pytest-dev/pytest | MIT |

The toolkit accepts free and open-source licenses that permit use and
redistribution without mandatory royalties. Check the terms of the actual
distribution, including transitive dependencies, rules and data. Preserve
required notices and license texts, and meet any source availability or other
copyleft obligations. The security package's dependencies include
typing-extensions (PSF-2.0), Pygments (BSD-2-Clause) and cffi (MIT-0).

Versions and available integrity hashes are recorded in manifest/sources.lock,
install/pins.sh and package lockfiles. Review upstream licenses when upgrading.
