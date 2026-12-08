// The leveling of the voice chat plugins (see leveler.h).
//
// lilv finds the Autogain among the LV2 plugins (in $LV2_PATH, else the usual directories), tells its ports and makes
// instances. The few declarations of LV2 and lilv this needs are here, so the build needs neither's headers: they
// are the stable ABI of LV2 1.x and lilv 0.x (lilv.h, lv2/core/lv2.h, lv2/urid/urid.h, lv2/options/options.h).
//
// Copyright the xtouch-daemon authors, AGPL-3.0-or-later.
#include "leveler.h"

#include <dlfcn.h>
#include <stdio.h>
#include <pthread.h>
#include <stdlib.h>
#include <string.h>

#define PLUGIN_URI "http://lsp-plug.in/plugins/lv2/autogain_stereo"
#define LV2_CORE "http://lv2plug.in/ns/lv2core#"
// the frames a leveler runs at once; a longer packet runs in parts
#define CHUNK 1024
#define MAX_PORTS 64
#define MAX_URIS 256

// -- LV2 ------------------------------------------------------------------------------------------------------------

typedef void *LV2_Handle;
typedef uint32_t LV2_URID;

typedef struct {
	const char *URI;
	void *data;
} LV2_Feature;

typedef struct LV2_Descriptor {
	const char *URI;
	LV2_Handle (*instantiate)(const struct LV2_Descriptor *, double, const char *, const LV2_Feature *const *);
	void (*connect_port)(LV2_Handle, uint32_t, void *);
	void (*activate)(LV2_Handle);
	void (*run)(LV2_Handle, uint32_t);
	void (*deactivate)(LV2_Handle);
	void (*cleanup)(LV2_Handle);
	const void *(*extension_data)(const char *);
} LV2_Descriptor;

typedef struct {
	void *handle;
	LV2_URID (*map)(void *, const char *);
} LV2_URID_Map;

typedef struct {
	int context;
	uint32_t subject;
	LV2_URID key;
	uint32_t size;
	LV2_URID type;
	const void *value;
} LV2_Options_Option;

// -- lilv -------------------------------------------------------------------------------------------------------------

typedef struct {
	const LV2_Descriptor *lv2_descriptor;
	LV2_Handle lv2_handle;
	void *pimpl;
} LilvInstance;

static struct {
	void *library;
	void *(*world_new)(void);
	void (*world_load_all)(void *);
	void (*world_free)(void *);
	const void *(*world_get_all_plugins)(const void *);
	void *(*new_uri)(void *, const char *);
	void (*node_free)(void *);
	const char *(*node_as_string)(const void *);
	const void *(*plugins_get_by_uri)(const void *, const void *);
	uint32_t (*plugin_get_num_ports)(const void *);
	const void *(*plugin_get_port_by_index)(const void *, uint32_t);
	void (*plugin_get_port_ranges_float)(const void *, float *, float *, float *);
	LilvInstance *(*plugin_instantiate)(const void *, double, const LV2_Feature *const *);
	void (*instance_free)(LilvInstance *);
	const void *(*port_get_symbol)(const void *, const void *);
	bool (*port_is_a)(const void *, const void *, const void *);
} lilv;

static bool load(void **target, const char *name) {
	*target = dlsym(lilv.library, name);
	return *target != NULL;
}

// -- URIs, for the plugin's urid:map --------------------------------------------------------------------------------

static pthread_mutex_t uris_lock = PTHREAD_MUTEX_INITIALIZER;
static char *uris[MAX_URIS];
static uint32_t uri_count;

static LV2_URID map_uri(void *unused, const char *uri) {
	(void) unused;
	LV2_URID id = 0;
	pthread_mutex_lock(&uris_lock);
	for (uint32_t i = 0; i < uri_count && id == 0; i++) {
		if (strcmp(uris[i], uri) == 0) {
			id = i + 1;
		}
	}
	if (id == 0 && uri_count < MAX_URIS && (uris[uri_count] = strdup(uri)) != NULL) {
		id = ++uri_count;
	}
	pthread_mutex_unlock(&uris_lock);
	return id;
}

static LV2_URID_Map map = {NULL, map_uri};

// -- the Autogain and its ports ---------------------------------------------------------------------------------------

enum port_kind { OTHER, AUDIO_IN, AUDIO_OUT, CONTROL };

static void *world;
static const void *plugin;
static bool tried;
static uint32_t port_count;
static enum port_kind kinds[MAX_PORTS];
static char *symbols[MAX_PORTS];
static float defaults[MAX_PORTS];
// the audio ports, left and right; the meter of the gain
static uint32_t inputs[2], outputs[2];
static int gain_port = -1;

static int32_t max_block = CHUNK;
static int32_t min_block = 1;
static LV2_Options_Option options[3];
static LV2_Feature map_feature = {"http://lv2plug.in/ns/ext/urid#map", &map};
static LV2_Feature options_feature = {"http://lv2plug.in/ns/ext/options#options", options};
static LV2_Feature bounded_feature = {"http://lv2plug.in/ns/ext/buf-size#boundedBlockLength", NULL};
static const LV2_Feature *features[] = {&map_feature, &options_feature, &bounded_feature, NULL};

struct leveler {
	LilvInstance *instance;
	float controls[MAX_PORTS];
	float in[2][CHUNK];
	float out[2][CHUNK];
};

// Finds the ports of the Autogain: false if they are not as expected.
static bool read_ports(void) {
	void *audio = lilv.new_uri(world, LV2_CORE "AudioPort");
	void *control = lilv.new_uri(world, LV2_CORE "ControlPort");
	void *input = lilv.new_uri(world, LV2_CORE "InputPort");
	float minimum[MAX_PORTS], maximum[MAX_PORTS];
	port_count = lilv.plugin_get_num_ports(plugin);
	bool fits = port_count <= MAX_PORTS && audio != NULL && control != NULL && input != NULL;
	unsigned audio_in = 0, audio_out = 0;
	if (fits) {
		lilv.plugin_get_port_ranges_float(plugin, minimum, maximum, defaults);
	}
	for (uint32_t i = 0; fits && i < port_count; i++) {
		const void *port = lilv.plugin_get_port_by_index(plugin, i);
		symbols[i] = strdup(lilv.node_as_string(lilv.port_get_symbol(plugin, port)));
		bool is_input = lilv.port_is_a(plugin, port, input);
		if (lilv.port_is_a(plugin, port, audio)) {
			kinds[i] = is_input ? AUDIO_IN : AUDIO_OUT;
			if (is_input && audio_in < 2) {
				inputs[audio_in++] = i;
			} else if (!is_input && audio_out < 2) {
				outputs[audio_out++] = i;
			}
		} else if (lilv.port_is_a(plugin, port, control)) {
			kinds[i] = CONTROL;
			if (defaults[i] != defaults[i]) {  // NaN: no default
				defaults[i] = minimum[i] == minimum[i] ? minimum[i] : 0.0f;
			}
			if (symbols[i] != NULL && strcmp(symbols[i], "g_g") == 0) {
				gain_port = (int) i;
			}
		} else {
			// the atom ports to and from its window, which it needs not
			kinds[i] = OTHER;
		}
	}
	lilv.node_free(audio);
	lilv.node_free(control);
	lilv.node_free(input);
	return fits && audio_in == 2 && audio_out == 2;
}

bool leveler_load(void) {
	if (tried) {
		return plugin != NULL;
	}
	tried = true;
	lilv.library = dlopen("liblilv-0.so.0", RTLD_NOW | RTLD_LOCAL);
	if (lilv.library == NULL) {
		return false;
	}
	bool loaded = load((void **) &lilv.world_new, "lilv_world_new")
			   && load((void **) &lilv.world_load_all, "lilv_world_load_all")
			   && load((void **) &lilv.world_free, "lilv_world_free")
			   && load((void **) &lilv.world_get_all_plugins, "lilv_world_get_all_plugins")
			   && load((void **) &lilv.new_uri, "lilv_new_uri") && load((void **) &lilv.node_free, "lilv_node_free")
			   && load((void **) &lilv.node_as_string, "lilv_node_as_string")
			   && load((void **) &lilv.plugins_get_by_uri, "lilv_plugins_get_by_uri")
			   && load((void **) &lilv.plugin_get_num_ports, "lilv_plugin_get_num_ports")
			   && load((void **) &lilv.plugin_get_port_by_index, "lilv_plugin_get_port_by_index")
			   && load((void **) &lilv.plugin_get_port_ranges_float, "lilv_plugin_get_port_ranges_float")
			   && load((void **) &lilv.plugin_instantiate, "lilv_plugin_instantiate")
			   && load((void **) &lilv.instance_free, "lilv_instance_free")
			   && load((void **) &lilv.port_get_symbol, "lilv_port_get_symbol")
			   && load((void **) &lilv.port_is_a, "lilv_port_is_a");
	if (loaded) {
		world = lilv.world_new();
	}
	if (world != NULL) {
		lilv.world_load_all(world);
		void *uri = lilv.new_uri(world, PLUGIN_URI);
		plugin = uri != NULL ? lilv.plugins_get_by_uri(lilv.world_get_all_plugins(world), uri) : NULL;
		lilv.node_free(uri);
	}
	if (plugin != NULL && !read_ports()) {
		plugin = NULL;
	}
	if (plugin != NULL) {
		LV2_URID integer = map_uri(NULL, "http://lv2plug.in/ns/ext/atom#Int");
		options[0] = (LV2_Options_Option) {0, 0, map_uri(NULL, "http://lv2plug.in/ns/ext/buf-size#maxBlockLength"),
										   sizeof(int32_t), integer, &max_block};
		options[1] = (LV2_Options_Option) {0, 0, map_uri(NULL, "http://lv2plug.in/ns/ext/buf-size#minBlockLength"),
										   sizeof(int32_t), integer, &min_block};
		options[2] = (LV2_Options_Option) {0};
	}
	return plugin != NULL;
}

bool leveler_available(void) {
	return plugin != NULL;
}

struct leveler *leveler_new(void) {
	if (plugin == NULL) {
		return NULL;
	}
	struct leveler *leveler = calloc(1, sizeof(struct leveler));
	if (leveler == NULL) {
		return NULL;
	}
	leveler->instance = lilv.plugin_instantiate(plugin, LEVELER_RATE, features);
	if (leveler->instance == NULL) {
		free(leveler);
		return NULL;
	}
	const LV2_Descriptor *descriptor = leveler->instance->lv2_descriptor;
	LV2_Handle handle = leveler->instance->lv2_handle;
	for (uint32_t i = 0; i < port_count; i++) {
		leveler->controls[i] = defaults[i];
		void *buffer = NULL;
		if (kinds[i] == CONTROL) {
			buffer = &leveler->controls[i];
		} else if (kinds[i] == AUDIO_IN) {
			buffer = leveler->in[i == inputs[1]];
		} else if (kinds[i] == AUDIO_OUT) {
			buffer = leveler->out[i == outputs[1]];
		}
		descriptor->connect_port(handle, i, buffer);
	}
	if (gain_port >= 0) {
		leveler->controls[gain_port] = 1.0f;
	}
	if (descriptor->activate != NULL) {
		descriptor->activate(handle);
	}
	return leveler;
}

void leveler_free(struct leveler *leveler) {
	if (leveler == NULL) {
		return;
	}
	if (leveler->instance->lv2_descriptor->deactivate != NULL) {
		leveler->instance->lv2_descriptor->deactivate(leveler->instance->lv2_handle);
	}
	lilv.instance_free(leveler->instance);
	free(leveler);
}

void leveler_set(struct leveler *leveler, const char *symbol, float value) {
	for (uint32_t i = 0; i < port_count; i++) {
		if (kinds[i] == CONTROL && symbols[i] != NULL && strcmp(symbols[i], symbol) == 0) {
			leveler->controls[i] = value;
			return;
		}
	}
}

void leveler_run(struct leveler *leveler, float *samples, uint32_t frames, uint16_t channels) {
	if (channels == 0) {
		return;
	}
	const LV2_Descriptor *descriptor = leveler->instance->lv2_descriptor;
	for (uint32_t done = 0; done < frames;) {
		uint32_t count = frames - done < CHUNK ? frames - done : CHUNK;
		float *part = samples + (size_t) done * channels;
		for (uint32_t i = 0; i < count; i++) {
			leveler->in[0][i] = part[(size_t) i * channels];
			// a mono voice plays on both sides, as the channel's filter hears it
			leveler->in[1][i] = channels > 1 ? part[(size_t) i * channels + 1] : leveler->in[0][i];
		}
		descriptor->run(leveler->instance->lv2_handle, count);
		for (uint32_t i = 0; i < count; i++) {
			part[(size_t) i * channels] = leveler->out[0][i];
			if (channels > 1) {
				part[(size_t) i * channels + 1] = leveler->out[1][i];
			}
		}
		done += count;
	}
}

float leveler_gain(const struct leveler *leveler) {
	return gain_port >= 0 ? leveler->controls[gain_port] : 1.0f;
}

// -- the leveling of the daemon and the levelers by name --------------------------------------------------------------

bool leveling_take(struct leveling *leveling, const char *line) {
	const char *command = strstr(line, "\"set_leveling\":");
	if (command == NULL) {
		return false;
	}
	const char *on = strstr(command, "\"on\":");
	leveling->on = on != NULL && strncmp(on + 5, "true", 4) == 0;
	leveling->count = 0;
	const char *next = strstr(command, "\"controls\":{");
	if (next != NULL) {
		next += strlen("\"controls\":{");
	}
	while (next != NULL && *next == '"' && leveling->count < LEVELING_CONTROLS) {
		const char *end = strchr(next + 1, '"');
		struct leveling_control *control = &leveling->controls[leveling->count];
		if (end == NULL || end[1] != ':' || (size_t) (end - next - 1) >= sizeof(control->symbol)) {
			break;
		}
		memcpy(control->symbol, next + 1, (size_t) (end - next - 1));
		control->symbol[end - next - 1] = '\0';
		char *after;
		control->value = strtof(end + 2, &after);
		if (after == end + 2) {
			break;
		}
		leveling->count++;
		next = *after == ',' ? after + 1 : NULL;
	}
	leveling->version++;
	return true;
}

void leveling_apply(const struct leveling *leveling, struct leveler *leveler) {
	for (size_t i = 0; i < leveling->count; i++) {
		leveler_set(leveler, leveling->controls[i].symbol, leveling->controls[i].value);
	}
}

struct leveler *kept_find(struct kept_levelers *kept, const char *name) {
	for (size_t i = 0; i < kept->count; i++) {
		if (strcmp(kept->entries[i].name, name) == 0) {
			kept->entries[i].used = ++kept->uses;
			return kept->entries[i].leveler;
		}
	}
	return NULL;
}

// The place for a new leveler (see kept_put), KEPT_LEVELERS if there is none.
static size_t place_of(const struct kept_levelers *kept, bool (*in_use)(const struct leveler *)) {
	if (kept->count < KEPT_LEVELERS) {
		return kept->count;
	}
	size_t place = KEPT_LEVELERS;
	for (size_t i = 0; i < kept->count; i++) {
		if (!in_use(kept->entries[i].leveler)
			&& (place == KEPT_LEVELERS || kept->entries[i].used < kept->entries[place].used)) {
			place = i;
		}
	}
	return place;
}

bool kept_has_place(const struct kept_levelers *kept, bool (*in_use)(const struct leveler *)) {
	return place_of(kept, in_use) < KEPT_LEVELERS;
}

struct leveler *kept_put(struct kept_levelers *kept, const char *name, struct leveler *leveler,
						 bool (*in_use)(const struct leveler *)) {
	size_t place = place_of(kept, in_use);
	if (place == KEPT_LEVELERS || kept_find(kept, name) != NULL) {
		return leveler;
	}
	struct leveler *replaced = place < kept->count ? kept->entries[place].leveler : NULL;
	kept->count += place == kept->count;
	snprintf(kept->entries[place].name, KEPT_NAME, "%s", name);
	kept->entries[place].leveler = leveler;
	kept->entries[place].used = ++kept->uses;
	return replaced;
}
