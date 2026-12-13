# Coding agents

A coding agent is an AI assistant that runs commands and edits files in your terminal, e.g. Claude Code, Codex or
Gemini CLI. It can set up the configuration for you from a description in your own words, e.g. "my Bluetooth
headphones on the first strip while they are connected, and Discord next to them during a call". This page shows how
to start it so that it knows the configuration and checks its work.

## Start the agent

Open the agent in the directory of the configuration, `~/.config/xtouch-daemon`, and tell it to read the guide
first:

```
Run `xtouch-daemon agent-guide` and follow it. Keep a copy of my configuration as config.before.toml first.
Then set up my control surface: strip 1 switches between my headphones and my speakers,
Firefox on strip 2, Discord on strip 3 during a call.
```

`xtouch-daemon agent-guide` prints a guide for agents that matches your installed version; run it yourself to read
what the agent is told. It explains the words of the configuration to the agent (see
[Channels, states and slots](../configuration/slots.md)):

- a channel is something a strip controls, e.g. your headphones or Firefox,
- a slot is the entry of the configuration for one strip, numbered 1 to 8 from the left: a list of what the strip
  can show, best first,
- a state is something that is on or off, e.g. a call,
- a pool hands out to a strip whatever comes next: `auto` the next application that plays, or a person in the voice
  chat.

It also tells the agent what to ask you, and which commands check its work. If you have no configuration file yet,
the agent starts from the example that `xtouch-daemon init-config` writes.

The agent reads your configuration, the names of your outputs, inputs and applications, and the output of the
commands, and sends them to the company that runs its AI model. That includes the password of `[mqtt]` and the token
of `[homeassistant]` if your file has them. To keep them out of the file, put them into files of their own and name
those with `password_file` and `token_file` (see [Home Assistant](home-assistant.md)).

## What the agent does

With the guide, the agent works in these steps:

1. It looks at what is there: your configuration, your outputs and inputs, and the applications that play now.
   `xtouch-daemon check-config --live` tells it, for example, that your webcam's microphone has no channel yet, or
   that the Bluetooth headphones of the file are not connected now.
2. It asks you in its chat what you do: which headphones you use, whether you play games or use a voice chat. You
   don't need to know the words of the configuration.
3. It writes a draft next to your file, `config.draft.toml`, and leaves your file as it is. It checks the draft with
   `xtouch-daemon check-config -c config.draft.toml --diff config.toml --live`. The check names each mistake with
   its line, and `--diff` lists what the draft changes, one line per change:

    ```
    slot 3 auto -> discord: when call
    ```

    The line names the slot, what it showed before the arrow and what it shows after it. After `when` come the states
    that must be on for the change. Here strip 3 shows the channel `discord` instead of the pool `auto` while the state
    `call` is on.

    The agent shows you these changes and waits until you agree.
4. Then it replaces your file with the draft and runs `xtouch-daemon reload`. The daemon loads a changed file by
   itself within a second or two, but the agent can't see whether that worked. `reload` tells it: a good file
   prints `loaded`. For a file with mistakes it prints them, and the daemon goes on with the configuration it ran
   before, so your control surface keeps working.
5. It checks with `xtouch-daemon status` that the strips show what you asked for.

The daemon loads only `config.toml`, so the draft changes nothing on your control surface until the agent moves it
over the file. To go back after that, copy `config.before.toml` back over `config.toml`, or keep your configuration
in git.

## Tips

- Describe situations, not options: "while I game", "when my headphones are off", "during a call".
- When a strip keeps changing, ask the agent to find out why. Keep the agent open while the strip changes: the guide
  tells the agent how to record what happens and find the cause.
- The agent edits the same file as the [GUI](gui.md). When you save in the GUI after the agent changed the file,
  the GUI asks first whether to overwrite it or to load the agent's version.

Every command the agent uses is in [Commands](../reference/commands.md).
