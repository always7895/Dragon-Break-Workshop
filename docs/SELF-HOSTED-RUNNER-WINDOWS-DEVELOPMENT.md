# Windows development runner

Follow [AGENTS.md](../AGENTS.md), [governance](PROJECT_GOVERNANCE.md) and the [active registry](../config/project-event-registry.json). Event90 permits bounded repository development; `CURRENT_EFFECTIVE_RUNTIME_AUTHORITY=ALL_FALSE` grants no installation, game/profile, promotion or release authority.

## Before a development job

- Use only an already provisioned, owned, independently verified runner with the checkpoint's exact labels and pinned tools. Labels alone do not establish trust. Keep the owner-retained external runner in place; do not stop, move or reconfigure services under a documentation task.
- Enforce same-repository PR isolation and reviewed branch conditions before assignment. Never run fork PR code on a trusted runner. Revalidate source head, directory, executable identities and ownership.
- Verify available free capacity and USD0 controls before triggering CI. Exhaustion is a blocker, not permission to pay, expose the private repository or replace required lanes.
- Use bounded execution; preserve original results, privacy controls and exact artifact bindings. Skipped, zero-step, startup-failed or stale-head jobs are not PASS. Required platform/race/format/test/vet/secret/quality lanes remain mandatory; Windows success alone does not establish Ubuntu parity or release qualification.

## Historical context

The [Event97 contract](../config/event97-self-hosted-continuity-contract.json) retains historical labels, workflow/document identities and artifact requirements. Its workflow is absent from the accepted source tree; prior objects remain in Git history. This page neither recreates nor authorizes it.

Preserve Event89 runtime bytes and Event95–97 evidence. Old download, registration, service/toolchain setup and hardware-collection instructions are not current procedures. Event96's no-network/cloud/credential-read/Skyrim-or-MO2-write restrictions remain constraints, not permission. Never put registration credentials in files, chats or logs. Historical continuity exceptions cannot replace today's required validation lanes.
