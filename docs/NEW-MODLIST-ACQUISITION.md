# New modlist acquisition (`acquire-new-modlist`)

`python tools/modops.py acquire-new-modlist` accepts only the immutable install-plan projection of a current, parent-indexed S5 seal. A legacy [planner](NEW-MODLIST-PLANNER.md) `SELECTED` document is not acquisition authority. The command fetches exact SHA256-bound archives into a dedicated cache; it does not extract, install, enable, patch or launch. A `COMPLETE` manifest binds the seal digest and feeds the separate [trial installer](NEW-MODLIST-INSTALL.md).

**Production acquisition remains disabled.** `selected_tools` and `automated_acquisition` are not enabled by this cutover. Current S3 observations do not supply qualified S4 resource/quality evidence, and the shipped S5 tool mappings are empty. Missing evidence stays unknown; it is not replaced with synthetic qualification. Tests use temporary S4/S5 fixtures, invented hosts and archives, and fake transport.

The owned driver currently has no production producer for the indexed S4 input descriptor. Missing input ends as `NOTHING_ELIGIBLE` / `S4_EVIDENCE_UNAVAILABLE`, before selection or acquisition; the CLI example below is not a route around that missing evidence.

```powershell
# check (the default): nothing is requested, copied or written except the report
python tools/modops.py --report acq-check.json acquire-new-modlist --sealed-root <owned-selected-root> --seal-sha256 <exact-digest> --plan <owned-projection> --candidates candidates.json --request request.json --hardware hardware.json --cache <cache> --manifest acquisition.json [--local <folder> ...] [--target-mo2 <MO2>]
# acquire
python tools/modops.py --report acq-report.json acquire-new-modlist ... --execute [--max-mib 8192] [--deadline-s 3600] [--min-free-mib 2048]
```

| Exit | Meaning |
|---|---|
| 0 | `--execute`: every archive is verified in the cache and the manifest is `COMPLETE`. Check mode: `SKIPPED`, nothing acquired, nothing needs a person |
| 3 | NEEDS_HUMAN: an eligible sealed route lacks Nexus entitlement, or its current acquisition capability is disabled |
| 4 | DEFER: owner activity, a rate limit, network failure, truncation or deadline; this is not permission to resume an owned pipeline run |
| 1 | FAIL: a refused plan, input or path, a wrong hash, an oversize archive, a cache conflict or a refused destination |

## Seal and immutable projection

The [owned pipeline](AUTOPILOT.md#sealed-selection-and-downstream-cutover-s6a) records S4 selection, the five predecessor lifecycle receipts, and S5 validation/provision/seal/verify before producing the plan. Projection does not rerun the legacy selector. Its exact variants, options, dependencies, source identities, request and target remain bound to the S4 proposal and seal.

Acquisition and installation check the current seal internally, including direct API calls with previously prepared writers. Verification checks the parent journal and indexed files, current policy/consent/formal baseline, S5 proof, exact plan bytes and bound inputs. Acquisition rechecks at requests and publication boundaries; the owned driver checks before and after dependent stages. A cached context is not authorization.

The Nexus adapter also checks the seal before reading a key or querying account entitlement. Direct adapter calls without a current seal make no entitlement, metadata or download request and create no cache.

- `PLAN_SEAL_REQUIRED`: no owned selected root or exact digest was supplied.
- `PLAN_SEAL_STALE`, `PLAN_SEAL_INVALID`, `PLAN_SEAL_INVALIDATED`: the current binding or proof is no longer usable.
- `PLAN_SEAL_PROJECTION_MISMATCH`: plan, run/trial, target, proposal binding or input bytes do not match.
- These refusals publish no ordinary acquisition manifest or command report. Guarded invalidation preserves old seal records; restoring bytes does not authorize reuse.
- A valid seal does not bypass the existing synthetic-catalogue, archive, cache, destination or installer checks.

`--execute` remains necessary but is not sufficient. Neither that flag nor a legacy plan creates a seal or enables a capability.

## Retrieval routes

Each candidate may declare `source.retrieval` (see the planner contract). The route is independent of `source.community`: any community can be a source, but only these routes fetch anything.

| Route | What is fetched |
|---|---|
| `manual` | Pre-selection information only: `ACQUIRE_MANUAL` / `MANUAL_DOWNLOAD`, with exact page, file, version and expected SHA256 and no website request. It is unsupported by S4 and cannot enter a sealed acquisition/install plan |
| `https` | The reviewed public URL (a DNS host on port 443, no credentials, no signed-link parameters) |
| `github-release` | The asset named `source.file_name` of `repo` at `tag`, via the GitHub API. A published asset digest must equal the expected SHA256. `GITHUB_TOKEN` (optional) goes only to `api.github.com` |
| `nexus` | Only for a Premium account: the account check `users/validate.json` comes first; a non-Premium, unknown or missing entitlement (or no key) ends as `ENTITLEMENT_REQUIRED` with the exact file page and **no download-link request**. With Premium: the file record must name `source.file_name` for exactly `mod_id`/`file_id`, then one `download_link.json` request |

The Nexus key is the one `nexus-check` uses (`NEXUS_API_KEY`, else MO2's saved login). It is sent only to `api.nexusmods.com`, whose requests never follow redirects, and it is never written to a report, manifest, error or log. Only `is_premium` of the account answer is read. Signed download links stay in memory. Login, CAPTCHA, payment and entitlement pages are never automated. An owner-supplied file does not convert a manual source into a qualified sealed route. Typed external-file handoff, local-source re-entry, quota/reset handling and shared acquisition-budget carry belong to the separate S6b contract; this cutover does not claim them.

## Order, cache and resume

Archives are handled in plan order. For each one: a verified copy in the cache, then `--local` copies (read only; the file name, or a browser's `name (1).7z`, only nominates a file, its bytes decide), then the route.

- The cache is `<cache>/archives/<sha256>/<file name>`, marked by `<cache>/.modops-acquisition-cache`. An absent or empty folder becomes the cache on `--execute`; a non-empty folder without that marker, a foreign marker, or a linked subfolder is refused.
- A cached file is hashed every run. The right bytes are `ACQUIRED` without any request; other bytes, a link or a hard-linked file are a `CACHE_CONFLICT`, kept for inspection and never replaced or deleted. A cached file larger than `--max-mib` is `OVERSIZE` before it is hashed, and is kept.
- Downloads and local copies stream into a new, exclusively created `partial/<sha256>.<random>.part`, are checked for size, free space and SHA256, and are then moved to their final name without replacing anything. On any failure only that partial file is removed. Partial files of other runs are reported and kept.
- Free space: a known size (a local copy, a `Content-Length`) must fit above `--min-free-mib` before the first byte. While writing, no block is written beyond the room measured above the reserve; the drive is measured again whenever a block does not fit and every 64 MiB, so an unknown length (chunked) never writes into the reserve. The count is in bytes; file-system allocation granularity can use slightly more.
- Verified-cache reuse is file-granular; there are no byte-range resumes. It does not authorize resuming a terminal owned run or reusing an invalidated seal. A new owned run needs fresh evidence and its own selection/seal.

## Network boundaries

- https on port 443 only, for the first URL and every redirect (at most 5). Every destination must be a DNS name or address whose resolved addresses are all public: loopback, private, link-local, IPv6 site-local (`fec0::/10`), shared, reserved and multicast addresses are refused, and so are IPv6 forms embedding a non-public IPv4 address (IPv4-mapped, 6to4, Teredo); IPv4-compatible, IPv4-translated and NAT64 (`64:ff9b::/96`) forms lie in the reserved `::/8` and are refused whole. Each property is tested explicitly, not through Python's `is_global` alone. The connection goes only to the checked addresses, with the certificate verified for the host.
- Headers given for the first URL never follow a redirect. The keyed API requests refuse redirects outright.
- Limits: `--max-mib` per archive (a larger `Content-Length` or declared size is refused before reading), `--deadline-s` per archive, 60 s idle per socket operation, 8 MiB and 120 s per API answer (never beyond the archive's deadline), `--min-free-mib` kept free on the cache drive. A short body is `ACQUIRE_TRUNCATED` (DEFER). An API answer (account check, file record, download links, release) whose announced `Content-Length` does not arrive in full is `ACQUIRE_TRUNCATED` before any of it is read as JSON, so a truncated answer never authorizes a further request; an unreadable `Content-Length` refuses the answer.
- `--deadline-s` is one wall-clock budget per archive, started before its first name lookup: API answers, lookups, connections, TLS handshakes, the request, status line and headers, every redirect, the body, chunk sizes and trailers all count. Each blocking socket step gets at most the time left, so a peer trickling headers, chunk framing or trailers below the idle timeout still ends at the deadline (`ACQUIRE_DEADLINE`, DEFER), the connection is closed and only that archive's partial file is removed. Nothing is retried.
- Name lookups (`getaddrinfo`) have no timeout of their own and cannot be cancelled: each runs on one daemon thread whose result is discarded when the budget runs out first, and nothing is connected. While such a lookup still runs no other starts, so at most one such thread lives per process, until the operating system's resolver gives up; it sends only the name query.
- 429, or 403 with an exhausted rate limit (GitHub `X-RateLimit-Remaining: 0`, Nexus `X-RL-Hourly-Remaining` or `X-RL-Daily-Remaining: 0`), defers that provider for the rest of the run (`NOT_ATTEMPTED` for its later archives). This is classified before any access refusal, the Nexus account check included; another 401/403 needs a person. Nothing is retried within a run, and no paid fallback exists. Proxies are not used. The Nexus `X-RL-*` header names follow the public API documentation; they have not been observed live here.
- Offline tests exercise transport parsing and a local TLS handshake, not real retrieval qualification. No option disables the checks.

## Paths

Seal verification precedes destination authorization. Existing spelling and namespace checks still apply before ordinary output writers are admitted: ordinary spellings only (no device or extended-length prefix, stream colon or trailing dot or space), one local or UNC namespace.
- The implicit roots (the target's game folder and the configured MO2 instance and game) take part in the spelling and namespace checks too, before either writer exists: a configured MO2 on a local drive while the given paths go through a UNC share is refused, because the two spellings cannot be proven disjoint.
- A configured root on a drive that does not resolve refuses the run as well.
- The cache must not overlap the target MO2 instance, its game folder, the configured MO2 instance or game, the inputs or any `--local` folder.
- `--manifest` and `--report` must be outside the target, those folders, the cache and every `--local` folder (read only: a report never replaces a downloaded archive), must not be an input or each other, and must not be a link or a hard-linked file.
- A malformed or edited projection is refused without an ordinary manifest or report.
- A refused `--report` is never written, not even by the final report.
- Outputs are written through a new, exclusively created temporary file.
- The checks cannot close every race with another process changing folders between the check and the write.

## The manifest (`modops.new-modlist-acquisition.v3`, `--execute` only)

The owned S6a projection is `modops.new-modlist-plan.v3`, acquisition manifests are v3, and newly emitted install receipts are `modops.new-modlist-install.v3`; each binds the current S5 seal. Historical v1 planner/manifest and historical v1/v2 install receipts remain readable by the bounded, read-only audit validator only. That compatibility is **not** authorization to acquire, install, resume, or launch, and a historical receipt cannot impersonate current automated-policy evidence. The legacy `plan-new-modlist` command still produces v1 planning evidence without a seal; it is never an acquisition authority.

`status` (`COMPLETE` or `INCOMPLETE`), `seal_sha256`, the plan's file, `plan_id`, bytes and SHA256, the input bindings, the acquirer's SHA256, the catalogue, the cache root, and one item per archive: `state`, `status`, `code`, `detail`, and for `ACQUIRED` its `origin` (`cache`, `local`, `https`, `github-release`, `nexus`), `bytes` and cache-relative `path`. A manual source has no ordinary acquisition manifest because it cannot be selected and sealed. The installer rejects a manifest from another seal.

`install_inputs` (the plan's, with `archive_path`) is filled only when every archive is `ACQUIRED`; otherwise it is empty. `gaps` always lists what acquisition does not establish: the catalogue's claims, that a matching hash is not authenticity or safety, uninspected archive contents, that acquisition installs nothing (`INSTALL_NOT_RUN`), and the missing conflict, generator, zh-TW and runtime stages.
