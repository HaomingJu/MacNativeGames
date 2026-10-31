# Experimental isolated launch core

This directory contains source for a launch policy experiment, not an app,
installer or a complete launcher. It has not launched the real game and must
not be used to claim that gameplay or the save format is reliable.

The caller supplies two absolute paths: an existing, trusted application
support directory and the app's own Resources directory. The code creates a
new, marked experimental namespace and refuses to adopt an existing unmarked
directory. A save in that namespace persists across starts. It takes a
nonblocking exclusive lock, inherited by the child so killing the launcher
does not itself unlock a still-running host. It builds a new allowlisted host
environment, never reads preferences or environment files, and does not set
`DM_SAVE_SYNC`. It does not migrate a save, install an app, replace an app,
or delete another app's data.

`test_isolated_launch.py` compiles a synthetic host and launcher harness on
macOS. It checks save persistence across launches, ignored external environment
and a fake cloud preference, unmarked and malformed namespace rejection,
symbolic-link collisions, concurrent launches, and a launcher killed while
its child continues. The test does not launch a game or prove that the real
host preserves the inherited lock.

Before this core can be integrated, an app entry point must resolve and
validate trusted absolute app and support paths, check actual bundle resources,
and handle and present errors. The real host's inherited lock, app lifecycle,
input, audio, shader library, save commit and quit/reload behavior require
end-to-end tests. The source assumes trusted path components and is not a
defense against another same-user process maliciously replacing parent paths
between checks and the child's path-based operations. A deliberately copied
or forged identity marker is not proof of ownership. A failure during initial
namespace creation can leave an unclaimed directory requiring manual review;
the code does not remove it. No claim of durability across a power failure is
made. A valid launch policy does not make the current shader warnings or
graphics correct.
