"""
The mixer (`xtouch-mixer`), a window of its own: the backends of `qml/XTouch/Mixer`. `app` starts it, `backend` is
what its QML shows and does (`Mixer`), `audio` its own connection to the sound server (with the meters), `link` the
live view of the daemon (its channels and the requests to it), `settings` what it remembers.
"""
