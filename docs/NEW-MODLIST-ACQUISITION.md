# New modlist acquisition (`acquire-new-modlist`)

`python tools/modops.py acquire-new-modlist` is the stage after the [planner](NEW-MODLIST-PLANNER.md). It fetches the exact archives of a `SELECTED` plan into a dedicated cache, each bound to its expected SHA256. It installs, extracts, enables or patches nothing, and it never launches the game. [`install-new-modlist`](NEW-MODLIST-INSTALL.md) installs a `COMPLETE` result into a new trial profile; conflict analysis, generators, zh-TW coverage and runtime QA are later, unfinished stages.

**No production catalogue exists.** The candidates, hosts, keys and archives in `tests/test_modops_acquire.py` are invented test data served by a fake transport. They are not real mods, sources or recommendations.

```powershell
# check (the default): nothing is requested, copied or written except the report
python tools/modops.py --report acq-check.json acquire-new-modlist --plan plan.json --candidates candidates.json --request request.json --hardware hardware.json --cache <cache> --manifest acquisition.json [--local <folder> ...] [--target-mo2 <MO2>]
# acquire
python tools/modops.py --report acq-report.json acquire-new-modlist ... --execute [--max-mib 8192] [--deadline-s 3600] [--min-free-mib 2048]
```

| Exit | Meaning |
|---|---|
| 0 | `--execute`: every archive is verified in the cache and the manifest is `COMPLETE`. Check mode: `SKIPPED`, nothing acquired, nothing needs a person |
| 3 | NEEDS_HUMAN: a manual download or a Nexus entitlement is missing, or the plan is `BLOCKED` |
| 4 | DEFER: a rate limit, network failure, truncation or deadline; rerun later |
| 1 | FAIL: a refused plan, input or path, a wrong hash, an oversize archive, a cache conflict or a refused destination |

## The plan must still be the plan

Before anything else, the acquirer reads the plan (strict JSON, 16 MiB) and the three planner inputs, and computes the plan again with the current `modops.py` (and `--target-mo2`, when the plan named a target: only its mod folder names are read). The supplied plan must be byte-identical to that result, as `plan-new-modlist` wrote it.

- `ACQUIRE_PLAN_STALE`: another planner build, changed input bytes (whitespace included) or a changed target made the plan. Make a new plan.
- `ACQUIRE_PLAN_TAMPERED`: the plan's bytes were edited (line endings included).
- `ACQUIRE_PLAN_BLOCKED` (exit 3), `ACQUIRE_PLAN_UNSUPPORTED`, `ACQUIRE_PLAN_INCOMPLETE`: nothing to acquire.
- `ACQUIRE_CATALOGUE_SYNTHETIC`: a synthetic catalogue can be checked but never acquired. `owner-reviewed` is the catalogue's own claim; the acquirer does not verify it.

The plan's `authorizes_download_or_install: false` stays true of the plan. Acquisition happens only with the separate `--execute`; without it the command is a check.

## Retrieval routes

Each candidate may declare `source.retrieval` (see the planner contract). The route is independent of `source.community`: any community can be a source, but only these routes fetch anything.

| Route | What is fetched |
|---|---|
| `manual` (default) | Nothing. The archive must be in a `--local` folder; otherwise a human action names the page, file, version and SHA256 |
| `https` | The reviewed public URL (a DNS host on port 443, no credentials, no signed-link parameters) |
| `github-release` | The asset named `source.file_name` of `repo` at `tag`, via the GitHub API. A published asset digest must equal the expected SHA256. `GITHUB_TOKEN` (optional) goes only to `api.github.com` |
| `nexus` | Only for a Premium account: the account check `users/validate.json` comes first; a non-Premium, unknown or missing entitlement (or no key) ends as `ENTITLEMENT_REQUIRED` with the exact file page and **no download-link request**. With Premium: the file record must name `source.file_name` for exactly `mod_id`/`file_id`, then one `download_link.json` request |

The Nexus key is the one `nexus-check` uses (`NEXUS_API_KEY`, else MO2's saved login). It is sent only to `api.nexusmods.com`, whose requests never follow redirects, and it is never written to a report, manifest, error or log. Only `is_premium` of the account answer is read. Signed download links stay in memory. Login, CAPTCHA, payment and entitlement pages are never automated; a non-Premium account downloads by hand (Slow download is fine) and reruns with `--local`.

## Order, cache and resume

Archives are handled in plan order. For each one: a verified copy in the cache, then `--local` copies (read only; the file name, or a browser's `name (1).7z`, only nominates a file, its bytes decide), then the route.

- The cache is `<cache>/archives/<sha256>/<file name>`, marked by `<cache>/.modops-acquisition-cache`. An absent or empty folder becomes the cache on `--execute`; a non-empty folder without that marker, a foreign marker, or a linked subfolder is refused.
- A cached file is hashed every run. The right bytes are `ACQUIRED` without any request; other bytes, a link or a hard-linked file are a `CACHE_CONFLICT`, kept for inspection and never replaced or deleted. A cached file larger than `--max-mib` is `OVERSIZE` before it is hashed, and is kept.
- Downloads and local copies stream into a new, exclusively created `partial/<sha256>.<random>.part`, are checked for size, free space and SHA256, and are then moved to their final name without replacing anything. On any failure only that partial file is removed. Partial files of other runs are reported and kept.
- Free space: a known size (a local copy, a `Content-Length`) must fit above `--min-free-mib` before the first byte. While writing, no block is written beyond the room measured above the reserve; the drive is measured again whenever a block does not fit and every 64 MiB, so an unknown length (chunked) never writes into the reserve. The count is in bytes; file-system allocation granularity can use slightly more.
- Resume is file-granular: a rerun keeps every verified archive and requests only the missing ones. There are no byte-range resumes.

## Network boundaries

- https on port 443 only, for the first URL and every redirect (at most 5). Every destination must be a DNS name or address whose resolved addresses are all public: loopback, private, link-local, IPv6 site-local (`fec0::/10`), shared, reserved and multicast addresses are refused, and so are IPv6 forms embedding a non-public IPv4 address (IPv4-mapped, 6to4, Teredo); IPv4-compatible, IPv4-translated and NAT64 (`64:ff9b::/96`) forms lie in the reserved `::/8` and are refused whole. Each property is tested explicitly, not through Python's `is_global` alone. The connection goes only to the checked addresses, with the certificate verified for the host.
- Headers given for the first URL never follow a redirect. The keyed API requests refuse redirects outright.
- Limits: `--max-mib` per archive (a larger `Content-Length` or declared size is refused before reading), `--deadline-s` per archive, 60 s idle per socket operation, 8 MiB and 120 s per API answer (never beyond the archive's deadline), `--min-free-mib` kept free on the cache drive. A short body is `ACQUIRE_TRUNCATED` (DEFER). An API answer (account check, file record, download links, release) whose announced `Content-Length` does not arrive in full is `ACQUIRE_TRUNCATED` before any of it is read as JSON, so a truncated answer never authorizes a further request; an unreadable `Content-Length` refuses the answer.
- `--deadline-s` is one wall-clock budget per archive, started before its first name lookup: API answers, lookups, connections, TLS handshakes, the request, status line and headers, every redirect, the body, chunk sizes and trailers all count. Each blocking socket step gets at most the time left, so a peer trickling headers, chunk framing or trailers below the idle timeout still ends at the deadline (`ACQUIRE_DEADLINE`, DEFER), the connection is closed and only that archive's partial file is removed. Nothing is retried.
- Name lookups (`getaddrinfo`) have no timeout of their own and cannot be cancelled: each runs on one daemon thread whose result is discarded when the budget runs out first, and nothing is connected. While such a lookup still runs no other starts, so at most one such thread lives per process, until the operating system's resolver gives up; it sends only the name query.
- 429, or 403 with an exhausted rate limit (GitHub `X-RateLimit-Remaining: 0`, Nexus `X-RL-Hourly-Remaining` or `X-RL-Daily-Remaining: 0`), defers that provider for the rest of the run (`NOT_ATTEMPTED` for its later archives). This is classified before any access refusal, the Nexus account check included; another 401/403 needs a person. Nothing is retried within a run, and no paid fallback exists. Proxies are not used. The Nexus `X-RL-*` header names follow the public API documentation; they have not been observed live here.
- Tests replace the name table and either the whole transport or, for the production transport, only the socket and the TLS layer: `http.client` still parses the status line, headers, chunk framing and trailers from an offline scripted peer on a fake clock, and one test runs the real TLS handshake against a silent local socket pair. There is no option that disables any check. No real retrieval has been qualified.

## Paths

Every path is checked before any input is read, with the planner's rules: ordinary spellings (no device or extended-length prefix, stream colon or trailing dot or space), one local or UNC namespace.
- The implicit roots (the target's game folder and the configured MO2 instance and game) take part in the spelling and namespace checks too, before either writer exists: a configured MO2 on a local drive while the given paths go through a UNC share is refused, because the two spellings cannot be proven disjoint.
- A configured root on a drive that does not resolve refuses the run as well.
- The cache must not overlap the target MO2 instance, its game folder, the configured MO2 instance or game, the inputs or any `--local` folder.
- `--manifest` and `--report` must be outside the target, those folders, the cache and every `--local` folder (read only: a report never replaces a downloaded archive), must not be an input or each other, and must not be a link or a hard-linked file.
- A malformed plan changes nothing here: the destinations are checked before the plan is read.
- A plan whose `planner` or `inputs` field has the wrong type is `ACQUIRE_PLAN_TAMPERED`.
- A refused `--report` is never written, not even by the final report.
- Outputs are written through a new, exclusively created temporary file.
- The checks cannot close every race with another process changing folders between the check and the write.

## The manifest (`modops.new-modlist-acquisition.v1`, `--execute` only)

`status` (`COMPLETE` or `INCOMPLETE`), the plan's file, `plan_id`, bytes and SHA256, the input bindings, the acquirer's SHA256, the catalogue, the cache root, and one item per archive: `state`, `status`, `code`, `detail`, and for `ACQUIRED` its `origin` (`cache`, `local`, `https`, `github-release`, `nexus`), `bytes` and cache-relative `path`. States: `ACQUIRED`, `MANUAL_DOWNLOAD`, `ENTITLEMENT_REQUIRED`, `HASH_MISMATCH`, `CACHE_CONFLICT`, `OVERSIZE`, `INSUFFICIENT_SPACE`, `NETWORK_FAILED`, `RATE_LIMITED`, `NOT_ATTEMPTED`, `BLOCKED`; check mode also reports `LOCAL_AVAILABLE` and `WOULD_FETCH`.

`install_inputs` (the plan's, with `archive_path`) is filled only when every archive is `ACQUIRED`; otherwise it is empty. `gaps` always lists what acquisition does not establish: the catalogue's claims, that a matching hash is not authenticity or safety, uninspected archive contents, that acquisition installs nothing (`INSTALL_NOT_RUN`), and the missing conflict, generator, zh-TW and runtime stages.
