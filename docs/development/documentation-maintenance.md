# Lightweight maintenance rationale

[Documentation index](../README.md)

Scope: documentation and bounded repository development, not runtime tuning. Public sources below were fetched without authentication or paid APIs on **2026-09-12**. This is a dated observation, not a claim that every page or upstream release is current forever.

## Adopted

| Source | Project decision |
|---|---|
| [Diátaxis](https://diataxis.fr/) separates tutorials, how-to guides, reference and explanation. | Route readers by task and label references/history. Do not manufacture a runtime tutorial where policy prohibits execution. |
| [Write the Docs: beginner's guide](https://www.writethedocs.org/guide/writing/beginners-guide-to-docs/) starts with a useful README and reader needs. | Keep the README short; put procedures, constraints and detailed evidence in linked documents. |
| [GitHub: about READMEs](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-readmes) recommends relative links within a repository. | Use portable relative links, a single documentation index and small reviewable Markdown changes. No documentation-site framework or build dependency is needed. |
| [Go diagnostics](https://go.dev/doc/diagnostics) describes profiling tools for identifying expensive code paths. | Require a concrete measured bottleneck before performance changes; do not claim speed or memory improvements from documentation edits. Profiling itself still requires applicable authorization. |

## Current observations and deferred upgrades

The [official Go download feed](https://go.dev/dl/?mode=json) returned **go1.27.1** and **go1.26.8** on 2026-09-12. The [release history](https://go.dev/doc/devel/release) dates both to 2026-09-01. The local development tool remains pinned to go1.26.5; a newer patch is an upgrade candidate, not permission to install it or proof that the cleanup blocker is fixed. No toolchain was upgraded.

[GitHub's current billing documentation](https://docs.github.com/en/billing/concepts/product-billing/github-actions) distinguishes free self-hosted usage from private-repository hosted quotas and storage. General pricing does not establish this account's current capacity, runner readiness or the required lane set; retain USD0 controls and verify all three before CI actions.

The [MO2 latest-release endpoint](https://api.github.com/repos/ModOrganizer2/modorganizer/releases/latest) returned [v2.5.2](https://github.com/ModOrganizer2/modorganizer/releases/tag/v2.5.2), published 2024-08-04. That is the endpoint's observed result, not proof of the newest release across every distribution channel or compatibility with this project's pinned environment.

The [Community Shaders latest-release endpoint](https://api.github.com/repos/doodlum/skyrim-community-shaders/releases/latest) returned **404**; no latest version was established from it. Repository activity is not release qualification. Neither result justifies installing/upgrading MO2, shaders, drivers or other dependencies, changing game settings, or making performance claims.

`go.mod` declares no third-party Go modules. It does **not** describe every development tool, workflow or local package manifest. Those have separate ownership, supply-chain and retention requirements; none was installed, removed or upgraded for this documentation work.

## Completion and validation boundary

Document review covers owned root, `docs/`, `.codex/` and packaging Markdown. Historical/version-bound records are classified and preserved, not rewritten as current procedures. Private archives, installed dependencies, generated evidence and Git topology are not disposable documentation; no whole-project minimality or performance result follows from this review.

The next concrete development task is [native-validation readiness](native-validation-readiness.md), not another cleanup framework. Check affected links, document byte bindings, policy mirrors and protected files first. Native tests require valid pins and the committed bounded execution protocol; tool drift, cleanup failures, exhausted free CI and missing independent evidence stay explicit blockers. A small local static check does not qualify implementation, historical replay, clean public export or release. See [Contributing](../../CONTRIBUTING.md).
