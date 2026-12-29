# Distribution notes for the local candidate

AgentHarbor core retains the supplied [Apache-2.0 license](LICENSE).
The historical source-only test TAR is part of this distribution under
the same license. Its checksum must remain unchanged.

The manual AstraBooster reference in third_party/AstraBooster comes from
566753c8e22d7711bcee47bb288b242d381aa565. Copyright 2026 DRMZ Lab
contributors. Its [MIT license](third_party/AstraBooster/LICENSE) and
[original notice](third_party/AstraBooster/NOTICE.md) apply to that subtree.
The local instruction variant informed the implementation. The Claude Code
plugin bundles a copy of the skill and its references under
`plugins/claude-code/skills/astra-booster/` with the same MIT terms.

The supplied Claude Code plugin manifest separately declares MIT. No
plugin-specific copyright or license text accompanied that declaration.
It is preserved as received. Confirm the intended terms with the maintainer
before external publication or separate plugin redistribution.

This review copy removes account names from CODEOWNERS and historical
records. Private repository references and numeric CI run and artifact
identifiers have been omitted. Historical reports are extracts only.
The source archive, private operational records and Git history are excluded.
The original source snapshot and changes are identified in the README,
changelog and accompanying report. No product endorsement is implied.
