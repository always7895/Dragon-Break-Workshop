#Requires -Version 7.0
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    $env:GOTOOLCHAIN = 'local'
    $requiredGo = 'go1.26.5'
    $actualGo = (& go env GOVERSION).Trim()
    if ($LASTEXITCODE -ne 0 -or $actualGo -ne $requiredGo) { throw "TOOLCHAIN_MISMATCH required=$requiredGo actual=$actualGo" }
    $unformatted = @(& gofmt -l ./cmd ./internal)
    if ($LASTEXITCODE -ne 0) { throw 'gofmt probe failed.' }
    if ($unformatted.Count -ne 0) { throw "GOFMT_SOURCE_DRIFT: $($unformatted -join ', ')" }
    go mod verify
    if ($LASTEXITCODE -ne 0) { throw 'go mod verify failed.' }
    go test -count=1 ./...
    if ($LASTEXITCODE -ne 0) { throw 'go test failed.' }
    go vet ./...
    if ($LASTEXITCODE -ne 0) { throw 'go vet failed.' }
    go test -race -count=1 ./...
    if ($LASTEXITCODE -ne 0) { throw 'go test -race failed.' }
    New-Item -ItemType Directory -Path build -Force | Out-Null
    $env:CGO_ENABLED = '0'
    $env:GOOS = 'windows'
    $env:GOARCH = 'amd64'
    go build -mod=readonly -trimpath -buildvcs=false -ldflags '-s -w -buildid=' -o build/ModOpsSupervisor.exe ./cmd/modops-supervisor
    if ($LASTEXITCODE -ne 0) { throw 'Windows build failed.' }
    Get-FileHash -LiteralPath build/ModOpsSupervisor.exe -Algorithm SHA256
}
finally { Pop-Location }
