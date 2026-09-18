# Contributing

Follow [AGENTS.md](AGENTS.md) and [project governance](docs/PROJECT_GOVERNANCE.md). Event90 permits bounded repository development; `CURRENT_EFFECTIVE_RUNTIME_AUTHORITY=ALL_FALSE` prohibits inferred runtime or release authority. Keep checkpoints Draft/unmerged and preserve the required routing → implementation → qualification → receipt-only child → independent receipt-head sequence.

## Small, reviewable changes

- Preserve existing work, immutable receipts and accepted RC21 Windows evidence in `fixtures/rc21/`. Do not use cleanup to delete linked worktrees or unique evidence.
- For documentation, update the [task index](docs/README.md), use relative links and distinguish current guidance from [historical records](docs/history/README.md). Check links, policy mirrors, protected bytes and any affected document bindings. A static check is not implementation qualification.
- Format changed Go files only. Keep Windows-facing PowerShell 5.1-compatible and preserve the required UTF-8 BOM in shipped packages; this grants no packaging or installation authority.

## Validation and cost

Revalidate executable pins and working directory before use. Run native commands through the unchanged committed bounded-native helper; retain original argv/results before assertions and check exit, cleanup, UTF-8 and postflight errors. Exit zero does not override a failed cleanup gate. Do not silently repin a changed tool.

Required code lanes include formatting, `go mod verify`, `go test -count=1 ./...`, `go vet ./...` and `go test -race -count=1 ./...`, plus every checkpoint-specific lane on the qualified platform/toolchain. Selected tests, SKIPs and unavailable or stale runs do not replace full validation.

FREE_ONLY, maximum paid spend USD0: freshly verify available free capacity before CI-triggering actions; never expose the private repository to obtain it. Pin new external Actions to full 40-character commit SHAs. Follow [SECURITY.md](SECURITY.md) for private reporting and separate clean-export qualification; never log credentials or enable unauthorized cloud/game writes.
