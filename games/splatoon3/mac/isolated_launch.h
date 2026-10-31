// Experimental launch core; no app bundle entry point or packaging integration.
#pragma once

// Both paths must be absolute and selected by a trusted app entry point: base
// is an existing Application Support directory, resources is this app's own
// Resources directory. This call blocks until the child exits. Return 0 only
// if it exits successfully; return nonzero on failure or concurrent launch.
int s3_isolated_launch(const char *base, const char *resources);
