# The loudness lab

`scripts/loudness_lab.py` plays an audio file through the real loudness filter of the daemon (the even loudness of
an `apps` channel, see [Profiles](../configuration/channels/applications.md#profiles)) and measures what comes out.
It runs several variants of the filter at once, so you can compare profiles and settings on the same sound. The
defaults of the profile `night` come from it. It needs PipeWire with `pipewire-pulse`, `pactl`, `pw-cat`,
`pw-record`, ffmpeg and `lsp-plugins-lv2`, so it never runs in CI.

```shell
# the loudest bursts and the longest quiet stretch of a film, through movies and night
uv run python scripts/loudness_lab.py film.wav --auto --variant movies --variant night

# two excerpts, the defaults of night against a harder compressor
uv run python scripts/loudness_lab.py film.wav --at 12:30 --len 20 --at 40:05 --len 30 \
    --variant night --variant night:compress_ratio=12,compress_above=-12
```

## What it does

1. It cuts the excerpts out of the file, one after the other: `--at mm:ss --len seconds` (repeatable), or with
   `--auto` the loudest bursts (`--bursts`, 8 by default, each with 10 s before and 3 s after) and the longest quiet
   stretch (with 15 s before, at most 60 s of it). Without either, it plays the whole file.
2. For each variant (`--variant profile` or `profile:option=value,...`, with the options of `[loudness.<profile>]`),
   it loads a null sink of its own (`pactl load-module module-null-sink`), a sink that plays nowhere. It starts the
   filter in a `pipewire` of its own, with the configuration of the daemon (`filter_config()` and `controls()` of
   `audio/loudness.py`), playing into that null sink.
3. It records each null sink (`pw-record --target <null sink> -P stream.capture.sink=true`), plays the excerpts into
   every filter at once (`pw-cat`), and stops.
4. It measures the momentary loudness (ffmpeg's `ebur128`, every 0.1 s) of the excerpts and of each recording. A
   recording starts before the playback: the lab aligns it by the lag at which the two series correlate best.
5. It prints a table, one row for the input and one per variant.

```text
variant  dialog LUFS loudest 3%   peak  quiet quiet end
input          -19.4      +11.8  +13.1  -28.2     -26.6
movies         -19.1      +10.1  +10.9  -24.2     -20.3
night          -19.4       +7.0   +7.9  -21.8     -18.1
```

- **dialog LUFS**: the loudness of the dialog, absolute: the median of the moments at which the input is within
  3 LU of its own median.
- **loudest 3 %**: LU the loudest 3 % of the moments stand over the dialog, on average: the screams and bangs.
- **peak**: LU the loudest moment stands over the dialog.
- **quiet**: LU the longest quiet stretch of the input (10 LU or more under the dialog, but not silent) stands under
  the dialog, by its median. **quiet end** is the same over its last third, where a slow lift has come up: this is
  where `max_lift` and `silence` show, e.g. the rumble of a quiet scene that comes up too loud.

`--keep DIR` keeps the excerpts, the configurations of the filters and the recordings, to listen to them.

## What it touches

The lab touches PipeWire only with its own temporary nodes: a null sink, a filter, a player and a recorder per
variant. Nothing plays on a sound device, and the default output stays as it is. At the end, also after an error or
Ctrl+C, the processes end and the null sinks are unloaded.

- Its nodes have names of their own (`xtouch_lab_...`) and no `xtouch.loudness`, so a running daemon leaves them
  alone. The player and the recorder are in a `node.link-group` of a filter chain, so the daemon shows them on no
  strip.
- WirePlumber restores the volume a program had last: it kept 33 % (-9.5 dB) for `pw-record`, which made the first
  recordings of the lab 9.5 dB too quiet. The lab sets `state.restore-props = false` on its streams, so WirePlumber
  neither restores nor remembers their volume, and sets every stream and null sink to 100 % besides.

## Findings

On a film of 30 minutes with screams of 0.3 to 0.8 s, 12 LU over the dialog:

- The Autogain of `movies` brings the loudest 3 % from 11.8 to 10.1 LU over the dialog. A smaller `peak_cap` (3 or
  1.5) and a quicker `fall` (6) change that by less than 1 LU: it follows the loudness over seconds and catches only
  part of a burst of half a second.
- A compressor after it catches them. With its threshold at `level` + 3 dB, it does next to nothing: the dialog of a
  film comes out of the Autogain about 9 dB under `level`, and the screams under the threshold. At -9 dB with a
  ratio of 8, the loudest 3 % come out 7 LU over the dialog. A lower threshold turns down more of the dialog for
  little more (at -12 dB: 6.4 LU, the dialog 1 dB quieter still).
- An RMS window of 80 ms turns the screams down as far as one of 10 ms, but the dialog less (1.1 dB instead of
  1.8 dB at -6 dB): its syllables are shorter than a scream. The release (100, 200 or 400 ms) makes no difference.
- The compressor turns the dialog down by about 2 dB: a makeup gain of 2 dB keeps it as loud as with `movies`.
- In the longest quiet stretch (rumble at about -47 LUFS), `silence` decides how far it comes up: at -50 it is lifted
  with the rest, at -45 or -42 it stays about 2.5 dB lower (4.5 dB at the end). `max_lift = 6` instead of 9 makes no
  difference there.
- A compressor with a ratio of 1 passes the sound as it is: the difference to a filter without it is below
  -110 dBFS.
