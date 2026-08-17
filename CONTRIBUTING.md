# Contributing

1. Keep changes bounded and preserve the accepted RC21 Windows evidence under `fixtures/rc21/`.
2. Run `gofmt -w .`, `go mod verify`, `go test -count=1 ./...`, `go vet ./...`, and `go test -race -count=1 ./...`.
3. Do not add automatic cloud invocation, credential logging, formal game/profile writes, or hard-failure overrides.
4. New external GitHub Actions must be pinned to a full 40-character commit SHA.
5. Any new executable, model route, or working directory must be revalidated immediately before use and represented in machine-readable evidence.
6. Windows-facing PowerShell must remain compatible with Windows PowerShell 5.1 and retain UTF-8 BOM in shipped packages.
