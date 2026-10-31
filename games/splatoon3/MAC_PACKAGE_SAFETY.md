# macOS packaging preparation

Status: no game package or installer is implemented here. An isolated launch
core is under development and tested with a synthetic host; see
[`mac/README.md`](mac/README.md) for its scope and unresolved limitations.

Do not enable a real build until offline gameplay, visual output, saving, and
loading the resulting isolated save across a fresh launch have all been
demonstrated. The existing graphics and shader findings in `BRINGUP.md` remain
release blockers. A successful shader translation count alone is not evidence
of correct rendering.

## Requirements for a real builder

- Keep all user inputs, generated game-derived files, keys and saves outside
  this repository. Use a new private work directory and an exclusive output
  destination. Never pass an existing app or its `.partial`, `.key` or
  `.key.partial` sidecars to an upstream packer. Exclusively reserve or isolate
  all destinations against concurrent writers; a one-time existence check is
  not a lock. Validate every artifact and publish only after the complete
  build succeeds.
- Implement and verify a dedicated launcher before packaging. It must use a
  separate, newly designated game save directory without migrating, deleting or
  overwriting existing saves. It must not inherit an external `DM_SAVE` setting,
  enable cloud synchronization from environment or saved preferences, or
  otherwise access a user's existing game profile by default. Isolated save
  creation, persistence across a fresh launch and no cloud access require tests.
- Pin the toolchain and configuration, check all shader translation diagnostics,
  default queries and metadata, and verify the full library's input stamp using
  the actual profile and map. Never edit or fabricate a stamp. A matching stamp
  establishes input identity, not shader correctness.
- Inventory the code and licenses of every new dependency, retain required
  notices and record exact source revisions. No precompiled binaries, generated
  shader outputs, game assets or private saves belong in the contribution.
- Consider available disk space including temporary copies and preserve the
  existing apps and their sidecars; an APFS clone should only be counted as a
  saving after its behavior and later write costs have been verified.

The separately built nxnative reference at commit
`bfc7088152cd509b80ae5df8eac2b5a0580c8214` has a macOS packer and launcher,
but they are not imported or wired into this directory. Its packer has cleanup
and replacement behavior that is unsafe for an existing destination; its
launcher has save and cloud configuration behavior that requires deliberate
isolation. That reference can inform future original implementation after its
license and dependency obligations are checked, but this document does not
assert that it is integrated or release-ready. The reference's `.app` workflow
is not a notarized or DMG installer.
