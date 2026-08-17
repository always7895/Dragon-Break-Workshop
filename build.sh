#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export GOTOOLCHAIN=local
required_go='go1.26.5'
actual_go="$(go env GOVERSION)"
if [[ "$actual_go" != "$required_go" ]]; then
  printf 'TOOLCHAIN_MISMATCH required=%s actual=%s\n' "$required_go" "$actual_go" >&2
  exit 23
fi
unformatted="$(gofmt -l ./cmd ./internal)"
if [[ -n "$unformatted" ]]; then
  printf 'GOFMT_SOURCE_DRIFT\n%s\n' "$unformatted" >&2
  exit 24
fi
go mod verify
go test -count=1 ./...
go vet ./...
go test -race -count=1 ./...
mkdir -p build
CGO_ENABLED=0 GOOS=windows GOARCH=amd64 \
  go build -mod=readonly -trimpath -buildvcs=false -ldflags="-s -w -buildid=" \
  -o build/ModOpsSupervisor.exe ./cmd/modops-supervisor
sha256sum build/ModOpsSupervisor.exe
