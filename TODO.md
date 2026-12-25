# TODO

## A fix for the deadlock in LSP Plugins

LSP Plugins (`lsp-plugins-lv2` 1.2.37) can hang while a plugin is loaded or freed, and with it the loudness filter or
the boost it runs in. We only avoid most of the loads (`STAY_LOADED` in `audio/filters.py`); a start of a filter still
has a small chance to hang. The fix is sent, and waits for its review:
[lsp-runtime-lib#8](https://github.com/lsp-plugins/lsp-runtime-lib/pull/8).

- The bug: `SharedMutex::unlock()` (`src/main/ipc/SharedMutex.cpp`) sets `nOwner` to `INVALID_THREAD_ID` after
  `pthread_mutex_unlock()`. A second thread of the process that takes the lock in between sets `nOwner` to itself, the
  first one then overwrites it, and the `unlock()` of the second returns `STATUS_BAD_STATE` without unlocking. The lock
  is never free again. The two threads are the one that loads or frees a plugin and the worker of `core::Catalog`
  (lsp-plugin-fw). The lock is in `/dev/shm/lsp-catalog-<user>.lock`, so all processes with an LSP plugin hang at
  their next use of it, until the process that holds it ends.
- The fix: clear `nOwner` before `pthread_mutex_unlock()` (and set it back if that fails), and the same for Windows. The
  branch for `flock()` keeps its order: there, `nOwner` is the lock between the threads of a process, so it is released
  last.
- Seen on 2026-12-24: the loudness filters of `browser` and `voip` hung in `lilv_plugin_instantiate()` and
  `lilv_instance_free()`. Reproduced with three processes that load and free `autogain_stereo` and `compressor_stereo`
  in a loop, with an `LD_PRELOAD` that waits a random time of up to 150 µs after each `pthread_mutex_unlock()` of a
  robust shared mutex: they hang within 100 to 3,500 rounds. Without the wait, 21,000 rounds didn't hang. Run it with
  a `/dev/shm` of its own (`bwrap --dev /dev`), or it hangs the filters that play.

Once a version with the fix is in Arch, `STAY_LOADED` can go.
