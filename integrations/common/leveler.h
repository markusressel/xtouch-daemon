// The leveling of the voice chat plugins: each participant plays as loud as the others. It runs the Autogain Stereo of
// LSP Plugins (the filter of the daemon's `loudness`), one per participant, loaded through lilv, which PipeWire loads
// its LV2 plugins with. Both are loaded at run time (dlopen): without them, the plugin works as before, unleveled.
//
// Threads: leveler_load, leveler_new and leveler_free allocate: never in the audio thread. leveler_run is real-time
// safe. The caller makes sure that no leveler runs while it is freed (the plugins: under their lock).
//
// Copyright the xtouch-daemon authors, AGPL-3.0-or-later.
#ifndef XTD_LEVELER_H
#define XTD_LEVELER_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

// The sample rate the levelers run at: Mumble's and TeamSpeak's.
#define LEVELER_RATE 48000

struct leveler;

// Loads lilv and the Autogain; false if one of them is missing (then leveler_new gives NULL). Once, the first call.
bool leveler_load(void);

// Whether leveler_load found both.
bool leveler_available(void);

// A new leveler at LEVELER_RATE, with the plugin's defaults; NULL without the Autogain or without memory.
struct leveler *leveler_new(void);

void leveler_free(struct leveler *leveler);

// Sets a control of the plugin by its symbol, e.g. "level"; an unknown one is ignored.
void leveler_set(struct leveler *leveler, const char *symbol, float value);

// Levels `frames` frames of `channels` interleaved samples in place (1 or 2 channels; more: the first two).
void leveler_run(struct leveler *leveler, float *samples, uint32_t frames, uint16_t channels);

// The gain it applies now, as a factor (the plugin's meter `g_g`), 1 before it ran.
float leveler_gain(const struct leveler *leveler);

// -- the leveling of the daemon and the levelers by name: what both plugins share, under their lock ----------------

#define LEVELING_CONTROLS 48
#define KEPT_LEVELERS 64
#define KEPT_NAME 256

struct leveling_control {
	char symbol[32];
	float value;
};

// The leveling the daemon asked for: on or off, and the controls; `version` counts the changes.
struct leveling {
	bool on;
	struct leveling_control controls[LEVELING_CONTROLS];
	size_t count;
	unsigned version;
};

// Takes {"set_leveling":{"on":true,"controls":{"level":-13.0,"max_amp":15.0}}}, a line of the daemon as
// json.dumps(..., separators=(",", ":")) writes it; false for another line.
bool leveling_take(struct leveling *leveling, const char *line);

// Gives a leveler the controls.
void leveling_apply(const struct leveling *leveling, struct leveler *leveler);

// The levelers, by the name of the participant, so that someone who comes back starts at their gain.
struct kept_levelers {
	struct {
		char name[KEPT_NAME];
		struct leveler *leveler;
		unsigned long used;
	} entries[KEPT_LEVELERS];
	size_t count;
	unsigned long uses;
};

// The leveler of a name, or NULL.
struct leveler *kept_find(struct kept_levelers *kept, const char *name);

// Whether a new leveler has a place: a free one, or one whose leveler `in_use` says nobody has.
bool kept_has_place(const struct kept_levelers *kept, bool (*in_use)(const struct leveler *));

// Keeps a leveler for a name, in place of the one used longest ago that nobody has, when all places are taken. Gives
// the leveler to free outside the lock: the replaced one; `leveler` itself without a place or with the name kept.
struct leveler *kept_put(struct kept_levelers *kept, const char *name, struct leveler *leveler,
						 bool (*in_use)(const struct leveler *));

#endif
