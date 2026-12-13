# Design: the GUI in Qt Quick

Status: done (2026-11-28). The window is Qt Quick (`gui/quick`) and the Qt Widgets window (`gui/qt`) is gone.

QML draws the window, and Python keeps deciding. With QML, everything that changes can move. A value animates to its
new one, a row that comes grows in while the rows under it slide along, and a page fades through to the next. Qt
Widgets could only fake that with pictures of widgets (see [Motion](motion.md) and the
[history of its technique](../history/motion-widgets.md)).

This page is the record of the design: the layers, the rules for QML, and why the parts are as they are. How the
window is built today is in [the architecture of the GUI](../architecture/gui.md).

## Layers

The layers stay as they are (see [the architecture of the GUI](../architecture/gui.md)):

- `gui/domain` decides everything, without Qt. It doesn't change for QML.
- `gui/quick` holds the backends: a `QObject` per part of the window, which turns the domain into properties, lists
  and slots for QML, and passes edits back to the `Editor`.
- `gui/quick/qml` holds the QML, which only shows what the backends have and calls their slots.

QML keeps no logic of its own beyond how things look and move. A decision in QML (what a row shows, whether a
button is enabled, what a click changes) belongs in a backend, where the tests and the coverage reach it.

## Files

| Part | Python (`gui/quick/`) | QML (`gui/quick/qml/`) |
|---|---|---|
| The engine, the theme, the icons | `engine.py`, `theme.py`, `icons.py` | `XTouch` (the singleton `Theme`) |
| The style of Qt's controls | | `XTouchStyle` (`Button`, `TextField`, ...) |
| Our own controls | | `XTouch.Controls` (`Card`, `Pill`, `Chip`, `Popover`, `Reveal`, ...) |
| Lists that change row by row | `models.py` (`KeyedListModel`) | |
| The application | `app.py` (`App`, `Dependencies`, `run_quick`) | |
| The window: menus, footer, dialogs, the service, the file, zoom, log | `window/` (`Shell`) | `XTouch.Window` (`Main`, `Rail`, `AppMenuBar`, `Footer`, `LogPanel`) |
| The drawing of the device | `device/` (`DevicePanel`) | `XTouch.Device` (`DevicePanel`) |
| The forms made from the models | `forms/` | `XTouch.Forms` |
| The pages | `pages/` (`SlotsPage`, `ChannelsPage`, `StatesPage`, `SettingsPage`) | `XTouch.Pages` |

`App` is the root object: `Main.qml` has it as its required property `app`, and hands it to each part. `App` has
the `Editor` (`app.editor`), the dependencies on the outside (`app.deps`), the page shown, and a backend per part
(`app.shell`, `app.device`, `app.slots`, `app.channels`, `app.states`, `app.settings`).

The parts meet at a few places, which the foundation fixes:

- Every page backend is a `PageBackend` (`pages/base.py`). The Edit menu asks the page shown what it can do
  (`editable`, a list of `cut`, `copy`, `paste`, `duplicate`, `remove`, `rename`) and does it (`edit(action)`).
  The list of problems shows an option with `reveal(path)`.
- The slot picked is `app.slots.slot` (1..8, 0 for none). A click on a strip of the drawing calls
  `app.slots.selectSlot(n)`, and the drawing marks the strip of `app.slots.slot`.
- The window shows a page with `app.showPage(name)`; `app.page` is the page shown.

## Rules

- **Our controls only.** `import QtQuick.Controls` gives the controls of our style (`XTouchStyle`): they take their
  colors, sizes and motion from `Theme`. A control we need beyond Qt's goes into `XTouch.Controls`, so every page
  has the same one. No colors or sizes as literals: `Theme.colors.*`, `Theme.space.*`, `Theme.radius.*`,
  `Theme.controlHeight`, `Theme.fontSize.*`.
- **Everything moves, through the theme's durations.** A value that changes animates with a `Behavior` of
  `Theme.fade` (a color, an opacity, a text through `FadeText`) or `Theme.resize` (a size, a position, something
  that comes and goes, with `Easing.OutCubic`), written as `ColorFade {}`, `NumberFade {}` or `ResizeAnimation {}`. A row that comes and goes is an item of a `ListView` with `add`,
  `remove` and `displaced` transitions, or a `Reveal`. The durations are 0 while `Motion.enabled` is off, in tests
  and screenshots, so a test sees the end at once.
- **Lists change row by row.** A list whose rows change is a `KeyedListModel`: `show(rows)` with a key per row
  that stays the same while the row is the same thing. A delegate then stays and animates its new values, instead
  of being made anew.
- **No popup windows.** A `Popup`, a `Menu`, the list of a `ComboBox` and a `ToolTip` stay items of the window
  (`popupType: Popup.Item`, which our style sets). The fixture `no_popups` fails a test in which a popup window
  shows. A second window of our own (a panel moved out of the window) is a `Window`, not a popup.
- **Names for the tests.** An item a test needs has an `objectName`: `rail_slots`, `page_channels`, `card_3`,
  `row_<key>`. `tests/support/quick.py` (`Ui`) finds items by it, clicks them, types into them and presses keys.
- **Keyboard first.** Everything that can be clicked can be reached with Tab and pressed with Space or Enter; a
  popover takes the focus and gives it back to its anchor when it closes. Shortcuts are `Shortcut`s or `Action`s of
  the window.
- **The wheel never changes a value** under the mouse: our `SpinBox`, `Slider` and `ComboBox` take the wheel only
  while they have the focus. A list scrolls with the wheel at the speed of the desktop.

## The tokens of `Theme`

`Theme` (`quick/theme.py`, with the numbers in `gui/domain/tokens.py`) is the one place of the values QML uses. Every
token has a docstring in `theme.py`.

| Token | What it is for |
|---|---|
| `Theme.colors.*` | The colors of the theme shown. `Theme.colors.scrim` is what a modal popup dims the window with. |
| `Theme.tone(name)` | The color of a tone: `good`, `warn`, `bad`, `neutral` or `accent`. Any other name is `neutral`. A pill, a banner, a row or a dot that has a tone asks for it here. |
| `Theme.layer.hover`, `Theme.layer.press` | The alpha of the text color over a surface while the mouse is on it or presses it: `Theme.tint(Theme.colors.text, Theme.layer.hover)`. |
| `Theme.wash.rest`, `hover`, `press`, `outline` | The alpha of a hue (a tone, a state, a channel) over a surface: the fill of a pill, a chip or a tone box, and its outline. |
| `Theme.space.*`, `Theme.radius.*`, `Theme.controlHeight`, `Theme.fontSize.*` | The spacing scale (`xxs` 2 for hairlines), the radii, the height of controls and the type scale. |
| `Theme.size.*` | The sizes of the parts of controls that no other token covers: the box of a check box, the track and knob of a switch, the handle of a slider, the scroll bar, the buttons of a spin box, the height of a pill, the inset of a segmented control, the widths of a menu, the opening size of the window and of a panel window, the least sizes of the panels and the configuration, the width of a dialog, the id field of an inspector and the grip of a pane handle. |
| `Theme.iconSize.small`, `medium`, `large`, `xlarge` | The sizes of icons: 14, 16, 18 and 22 px. `Icon` takes one as its `size`. |
| `Theme.dot.small`, `medium` | The sizes of a `Dot`: 8 and 10 px. |
| `Theme.focusWidth`, `Theme.colors.focus` | The width and the color of the outline of the control with the keyboard focus, and the width of a card that is picked or has a problem. A button, a switch, a check box and a slider show it for `visualFocus` (the keyboard); a field for `activeFocus`, since a click focuses it too. On a fill in the accent the ring is `on_accent`, or it would vanish. |
| `Theme.disabledOpacity` | The opacity of the surface of a control that is switched off (its background, track or indicator); its text is `text_muted`. A pill never looks disabled. |
| `Theme.rich(markup)` | Rich text with `@channel` (any color of the theme) as the color, and its links in the accent: worked out in Python (`Theme.resolveMarkup`). |
| `Theme.tipDelay`, `Theme.tipDelayLong` | How long the mouse rests before a tooltip shows: 400 ms (set by the style of `ToolTip`, so a tooltip needs no `delay`) and 600 ms for something with a lot of mouse traffic. |
| `Theme.tip(text)` | A tooltip as rich text, colored like the help of an option (`forms/help.py`), with its line breaks. The style of `ToolTip` shows every tooltip through it, in `Theme.fontSize.caption`, so a tooltip's text stays plain. |
| `Theme.fade`, `Theme.resize` | The durations of the motion (see [Motion](motion.md)). |

A value that fits no token and means something on its own (the alpha of a row that has passed) is a `readonly
property` of the item, with a comment that says what it is.

The controls that follow from the tokens are in `XTouch.Controls`: `Icon` (an icon of the set by `name`, `size`
and `color`; hidden without a name), `Dot`, `Divider` (a hairline, `vertical` or not), `HoverTip` (a tooltip for the
item it is in, which counts itself in a `group` while it shows), `SmoothScroll` (a column that scrolls with the wheel
at the speed of the desktop), `AnimatedList` (a list as high as its rows, with the transitions below),
`RichFadeText`, `ActionChoice` (a drop-down that picks an action and goes back to its placeholder), and the motion
parts: `ResizeAnimation`, `ColorFade`, `NumberFade`, `GrowTransition`, `FadeOutTransition` and `SlideTransition`. A
control that takes an icon names it `iconName` (`Pill`, `SegmentButton`, `IconButton`).

The parts the style and the controls share: `SurfaceFill` (the fill of a surface with the layers of hover and press and
the tint of a selection: buttons, rows, tabs, the segments of a group), `FieldFrame` in `XTouchStyle` (the frame of a
text field, a text area, a spin box and a drop-down: problem, focus, hover), `PopupBackground` and `PopupScrim` (the
card behind a popup and the dim behind a modal one), `PopupEnter` and `FadeInTransition` (the `enter` of a popup and of
a tooltip), and `TitleDetail` (a title with a muted line under it). `Segmented` is a `SegmentGroup` made from a list,
so there is one look of a group of buttons.

The `implicitWidth: Math.max(implicitBackgroundWidth + ...)` blocks at the top of the files of `XTouchStyle` are the
contract of Qt's templates (the implicit size of a control is its background and its content, whichever is larger).
They are copied from Qt's own styles on purpose and stay as they are.

## Tests

`tests/gui/quick/` drives the window offscreen with Qt's software renderer. The fixture `ui` is a window with a fake
systemctl, a fake sound server and the configuration of `tests/support/gui.py`; `make_ui(**dependencies)` makes
one with others. A test of a backend that needs no window builds the backend alone.

A mistake in a binding or a handler, such as a property read from `undefined`, is only a warning to QML: the item
shows nothing, and a test that doesn't look at it still passes. `make_ui` fails every test during which QML warns of
an error (`TypeError`, `ReferenceError`, ...).

The tests of the earlier widgets were ported part by part to the window in Qt Quick (the same behavior, checked
through the window), and went with the widgets.

## The parts of the migration

The window was built in parts that worked in their own files (the table above), so they could be done side by side:

1. **Foundation**: the engine, the theme, the style, the controls, the window with its rail and empty pages, the
   test harness.
2. **The window**: the menus and their shortcuts, the footer, dialogs, the service and the file on disk, the zoom, the
   theme, the log, where the panels are and what the window remembers.
3. **The drawing of the device**: the strips painted by `QQuickPaintedItem`s, the panel with the virtual device,
   hands, previews of the controls.
4. **The forms**: a row per option, its field by the kind of the option, the help, the problems.
5. **The pages**: Slots (the cards, the inspector, Simulate), Channels, States, Settings.
6. **The end**: the window in Qt Quick became the only one, `gui/qt` and its tests went, the screenshots and the docs
   followed. The switches `XTOUCH_GUI` and `XTOUCH_QML_CARDS` went with it.

## The drawing of the device

The drawing of the 8 strips is `gui/quick/device/`; its QML is `qml/XTouch/Device/`. The painting keeps the look of the
widgets it replaced (pixmap caches in `painting.py`).

- **Strips as items.** `StripItem` is a `QQuickPaintedItem` that paints a `StripPainter` (`device/strip.py`): plain
  `QPainter` code, no widget. The item tells it the theme mode, the pixel ratio, the focus and the hover. The mouse,
  hover, wheel, keys, cursor and tooltip arrive in the event methods of the item and go to the same code as before.
  The accent comes from `THEMES[mode].accent`, so no global of a toolkit is read.
- **`Drawing`** is the model of the whole drawing: where the strips sit (`positions`, `places()`), the size and scale,
  selection, Play and Select, drag to move a slot, the blink, the faces and the hand. `DrawingStage.qml` binds eight
  `StripItem`s to it. The strips glide aside while one is dragged with a `Behavior` of `Theme.resize`; the right-hand
  click menu is an in-window `Menu` made from `menuFor()`.
- **`DevicePanel`** (`app.device`) is the backend of the page: the bar (Select and Play, the pills of the live view,
  the mode and the virtual device, the test), the strips, the hands of the mouse and the test of the device. The pills
  open a `DetailsPopover` each, on the `Details` objects `liveDetails`, `modesDetails` and `virtualDetails`.
- **One owner of the live plumbing: the shell.** The panel owns no daemon, live view, preview, virtual device or
  trial. It reads `app.shell` (`live`, `live_preview`, `daemon`, `hosted`, `trying`, `drawing_status()`,
  `device_offer()`, `previewing()`), redraws on `shell.previewChanged` (which comes with every snapshot, edit and
  change of the place of the preview) and calls the shell for what its buttons do (`open_virtual_device`,
  `try_without_device`, `use_virtual_device`, `switch_to_device`, `restart_daemon`, `show_slot`, `move_slot`, `tell`).
  `shell.virtualDeviceOpened` makes it play on the virtual device. The window's `shutdown` is the shell's; the panel
  only ends the test of the device.
- **Previews of controls.** `PartPreview.qml` takes a `model`, a `PartPreviewModel(part)` with `part` one of
  `encoder`, `display`, `buttons` and `fader`. Call `model.play(frames)` with `gui.domain.demos.scene(...)` whenever
  the options change; the step shown stays. `cardColor` and `edgeColor` give the colors the corners and the edge are
  drawn in.
- **Previews of sequences.** `SequencePreview.qml` takes a `SequencePreviewModel(startup)`: 8
  `PartPreviewModel("strip")` (the whole strip) that it draws side by side. `model.play(pace)` plays a `Pace` from its
  start; the model works out the strips with `gui.domain.sequences.states_at`, which takes the steps and the wave
  (`wave_light`, `wave_fader`) from `hardware.surface`, so the preview and the device run the same sequence. It plays
  while the preview shows and the motion is on, a frame every 16 ms, and loops after a pause; `seek(time)` shows a
  moment of it (the tests). In a form a group with `preview` `startup` or `shutdown` gets it above its options
  (`previewSequence` of the row, `FormSequencePreview`); the settings page gives the options of `[device]` those
  groups (`sequence_group`).
- **Icons of the settings.** `gui/domain/setting_icons.py` has an icon for each entry of the navigation of Settings
  and for each option of its sections; a row shows the icon of its `RowSpec` before its name (`OptionRow.qml`), and
  the column of names makes room for it. A test fails for an option of those sections without an icon.
- **Screenshots.** `gui/quick/device/render.py` draws the strips without a window: `Scene` (one drawing at a scale,
  pixel ratio and theme) makes a `QImage` of the drawing, `render_strip` one of a strip.
- **Not done here.** Esc ends Simulate only while a strip has the focus; the slots part owns Simulate and its Esc.
- **No daemon.** The strips show `device_faces(None)`, dark strips with the "No type" badge,
  fainter. The strips do not show the file's looks until a daemon tells.

## The page Slots

Files: `gui/quick/pages/slots*.py` (`slots.py` is the backend `SlotsPage`; `slots_data.py` is pure data: rows, chips,
crumbs, the "why" steps; `slots_inspector.py` builds the complete map of the inspector, `slots_cards.py` has the
operations on a stack of candidates). `SlotsPage` shows and picks; three helpers hold the rest and the page passes the
slots QML calls on to them: `page.editing` (`slots_editing.py`: the candidates and the Edit menu), `page.place`
(`slots_place.py`: the option rows of the place) and `page.simulation` (`slots_what_if.py`: Simulate and the states).
The QML is `qml/XTouch/Pages/Slot*.qml` with the parts of the rows (`RailNode`, `RowRule`,
`ReasonBox`, `CandidateDrag`). The Python types of the page (`ConditionHelper`,
`SoundBadge`) are registered in `XTouch.Slots`; the page imports it.

- **What the page reaches** (the daemon's snapshot, requests, the twin, the sound server) is a `Live` dataclass in
  `SlotsPage.live` (or `deps.extra["slots_live"]`). The shell sets `live` (`Shell._wire_pages`), calls
  `show_live(snapshot)` for each snapshot (it also feeds the clock of the sound badges) and `show_place(note)` with
  `Shell.placeText`; the signal `simulated` is connected to `Shell.situation_changed`, which starts, changes or ends
  the preview. The drawing of the device picks with `selectSlot` and `slot`. `Live.show_channel` and `show_pool` stay
  empty until the page Channels can select an entry.
- **Cards** are `SlotCard`s with a `MovableRows` (a `KeyedListModel` that can move a row). A row's key is the
  candidate as the file has it, so a state change updates a row in place and only a real change inserts or removes
  one. A drag moves the rows aside by offset, then `reorder` writes the file; Ctrl+Up/Down use `moveCandidate`.
- **Rich text** keeps color tokens (`@state`, `@channel`) that `RichFadeText` resolves against `Theme.colors`, so a
  theme change recolors it live. Links get their color from their own style (rich text ignores `linkColor`).
- **Wheel**: `SmoothScroll` takes the wheel with a `WheelHandler` (a notch is `wheelScrollLines` x `lineHeight`, 20 px) and glides
  to the goal, so the next notch adds to it. It never flicks: rows are dragged.
- **Simulate** shows a panel (`SlotWhatIf`) under the bar; Esc ends it (a `Shortcut` of the page).
- **Edit menu**: `PageBackend.editable` calls the overridable `editable_actions()` (new, `[]` by default); the page
  answers by the card that has the focus.
- **Joins with the forms**: `SlotPlaceForm.qml` shows `slots.placeForm`, a `Form` (`forms/places.py` makes its rows
  from `look_options`: all optional, placeholders and help say what an unset option takes from the channel or pool,
  meter as one choice, buttons with their LED). `SlotControlParts.qml` shows `controls.entryForm(index)`, a `Form` per
  entry (rows by part, `id` only for Home Assistant; a part reset is removed and the entry refreshes). Both write
  through the form's `put` and the Editor; the old `setPlaceOption`/`setOption` slots are gone. The place form and the
  entry forms are made on first use, so the `FormContext` is created after the pages (it must be deleted after them).
- The share between the cards and the inspector is not remembered yet.

## The forms

`gui/quick/forms/` (Python) and `qml/XTouch/Forms/` (QML) make a form from the models, with one recursive row and no
code per option. The page Settings (`pages/settings.py`) is the first user; the pages Channels and States show their
forms the same way.

**In Python.** A `Form` is a list of rows over one place of the document:

```python
form = channel_form(forms_of(app), "output")  # the options of a channel of the type; `pool_form(...)` for a pool
form.retarget(("channel", "out"))  # the channel it shows now: the rows change in place
```

- `forms_of(app)` is the `FormContext` of the window: the sound server (`set_audio(state)`), the daemon's state
  (`snapshot`, `known`, `send`) and the entities of Home Assistant. The shell gives it what it knows; without it, the
  context reads the sound server in a thread on first use.
- A `RowSpec` binds an option to its suggestions, placeholder and link; `strips.py` makes them for a strip type. A
  page with other options builds its own `Form(context, specs, base=..., present=...)`.
- The rows are `form.rows`, a `FormRowsModel` with the roles `key`, `spec` (what an option is: its name, kind,
  choices, default; it changes only when the model does) and `info` (what it shows now: value, placeholder, problems;
  it changes with the document). A value that changes updates `info` in place; it never rebuilds a row.
- Edits go through `form.setValue(name, value)` and `form.reset(name)`: one step to undo per edit, typing in one
  option merges. Loading never writes. A form that is not `active` waits and shows the latest on `active = true`.
- `form.rest` has the problems no row shows, `form.reveal(name)` asks the view to scroll to a row and focus it.

**In QML.** `FormView { form: theForm }` shows a form. Rows come and go with `Reveal`, problems and help fade and
expand. The small pictures of a channel and a state (`UsedBy`, `HistoryBars`) are items of `XTouch.Pages`, not forms. `PartPreviewPlaceholder` stands where the preview of a group of parts (display,
encoder, buttons) belongs: now `FormPartPreview` (the `PartPreview` of `XTouch.Device`, its model from
`form.previewModel(part)`, replayed with `demos.scene` whenever the form refreshes). `FormView` puts it left of the
options of its group while it is wide (`form.previewWidth` + room), above them while narrow; the last row of the group
makes room for what the preview is taller by. `RowSpec` got `title` and `reset_tip`; `Form.strip` is set by
`channel_form`/`pool_form`.

**Settings.** `SettingsPage` has `entries` (the navigation), `sections` (a backend per section: `form`, `present`,
`add()`, `remove()`, `live`), `aliases`, `current`, `showSection(name)` and `reveal(path)`. The shell calls
`show_live(snapshot)` with the daemon's snapshots. The shell also gives the context the sound server, the snapshot, the
known devices and `send` (after the app is built, never while the pages are made), and the Home Assistant test shares
its one `EntitySource` (`context.entity_source`). The broker test and the plugin installers run in threads
(`pages/settings_support.py`), and only the latest result of a test shows.

## The window

`window/shell.py` (`Shell`, `app.shell` in QML) holds everything around the pages. The decisions that are not obvious:

- **The live plumbing is the shell's, once.** It owns the `LiveView`, the `LivePreview`, the watcher of the runtime
  directory, the daemon found, the daemon of "Try without a device" and the virtual device the window hosts
  (`shell.hosting`, `window/hosting.py`), the sound server as the forms see it (`shell.sound`, `window/sound.py`) and where the preview shows (`place`, `bar["places"]`). `refresh_preview` runs
  with every snapshot, edit and change of place: it fills the footer, emits `previewChanged` (the drawing follows) and
  gives the pages what the daemon tells (`_show_pages`). The drawing and the pages only read these. What the footer
  and the popovers show is built in `window/footer.py` and `window/popovers.py`; the size of the window is
  `window/geometry.py`.
- **Menus are data.** `window/menus.py` describes File, Edit, View and Help (text, keys, description, check state) and
  `AppMenu.qml` builds them. The same data gives the shortcuts (`Shortcut`s of the application, so they work in a text
  field too) and the popover of the keys. The window's undo wins over the undo of a text field through a
  `ShortcutOverride` filter (`window/keys.py`).
- **Dialogs are in the window.** `Dialogs.ask()` shows `DialogHost.qml` and waits in a nested event loop, as
  `QMessageBox.exec` did, so a flow such as save, ask about overwriting, save again stays one function. Tests give the
  window a `FakeDialogs` that answers at once.
- **Panels.** The device and the log each have a `Host` per side of the configuration; a host shows while its panel is
  there. A split does not follow items that are reparented in and out, so the panels are built once and move between
  hosts, the window of their own (`PanelWindow`, a QML window, never a popup) and a parking item. Place, visibility
  and size are in `QSettings` (`panels/<name>/...`, with the side it was at last for Dock). The View menu, the header
  of a panel (`PanelHeader.qml`: a menu of places, a window of its own and back, hide) and a drag of that header move
  them. While the header is dragged, a picture of the panel (`grabToImage`) follows the mouse, and the hosts open and
  close as they would after the drop: the host of the side the mouse is near gets a placeholder, the panel's own host
  shrinks to nothing, with the dock still in it (its header holds the mouse; reparenting it would end the drag).
  Hosts animate their `extent`, and set the split's preferred size from it, since the split overwrites a binding when
  its handle is dragged. `Panels.dropPlace` decides the side (near an edge), `window` (outside the main window) or
  nothing (farther in). A panel in a window of its own
  moves back by its header's button, not by a drag: the drag ends at the edge of its window.
- **Zoom** needs a new application: Qt scales a whole application at its start, so `run_quick` loops, one application
  per zoom, and a `Session` carries the document with its history, the page, the geometry and the trial daemon.
- **Pill popovers** are `Details` (Python rows) shown by `DetailsPopover.qml`; they rebuild while open.
- **The log** fills the `QTextDocument` of a `TextArea` from Python and asks the daemon only while the panel shows.
- **Hover tips** come from one event filter on the window: the first paragraph of the `tip` of the item under the mouse.

## The pages Channels and States

Both pages are an `EntryPage`: a list on the left, the entry picked (an inspector, the child of the page) on the right,
and a handle between them that keeps its place (`PaneSplit`; `PaneShare` keeps the share for the next start, once the
handle is let go). The page takes one backend, `entries`, which is an `EntryPageBackend` (`pages/entries.py`): the
list, picking and stepping, Add, Duplicate, Remove, the rename of an id (`rename`, `idProblem`) and the Edit menu.
`ChannelsPage` and `StatesPage` only fill in what differs.

An inspector is an `InspectorPane`: a column that scrolls and dips (`Dip`) when another entry comes. It starts with an
`EntryTitle` (the title and the `IdField`), and shows `UsedBy` and, for a state, `HistoryBars`; their data comes from
the backend (`usedBy`, `historyBars`). `StateInspector` is made of `StateHeader`, `StateForm` (rows with a
`LabeledRow`, one column of names) and `SwitchQuestion`.

**Shared items.** `EntryList` is the list (rows `(key, values)` with `kind`, `title`, `below`, `icon`, `problem`;
`kind: "header"` is a title of a group; a page adds a `trailing` item after the title: the dot of a state, the sound
badge of a channel). `EntryButtons` are Add, Duplicate and Remove under it. `ActionMenu` is a menu inside the window
(a `Popover`): `sections` is `[{title, items: [{action, text, icon, detail, enabled, children}]}]`, an entry with
`children` opens them under it, `triggered(action)` says which one was picked. `Segmented` is a row of buttons of which
one is checked: the page decides, so a switch that asks first stays on the old value until the answer.

**Channels.** `ChannelsPage` has `entries` (the list), `selection` (`("channel", name)` or `("pool", kind)`), `inspector`,
`add(action)`, `remove()`, `duplicate()`, `rename(new)` and the Edit protocol (`editable`, `edit(action)` with
`cut`, `copy`, `paste`, `duplicate`, `remove` and `rename`, `reveal(path)`). `channels_list.py` makes the rows and the Add menu from the document and the sound
server, `channels_inspector.py` what the right shows (`shownForm` is the form of the entry picked); `channels_forms.py` makes the form of a type the first time it shows (the QML builds it over several frames). Add on a device of the sound server (`device:output:<name>`) makes a
channel for it.

**States.** `StatesPage` has the same shape: `entries`, `current`, `inspector`, `liveInfo` (what the daemon says, the
override and the history), three forms (`modeForm`, `sourcesForm`, `delaysForm`), `states_data.py` for its words and `states_inspector.py` for
what the right shows (every key of its dicts is always there, with an empty value, so QML needs no guards). A
state is on while its sources are on or while a condition holds, never both: `setComposed(true|false)` asks first
(`switchQuestion`, `confirmSwitch()`, `cancelSwitch()`) when the switch removes something. The condition field is the
`ConditionField` of the page Slots.

**Tests.** `tests/gui/quick/test_channels.py`, `test_states.py` and `test_editing.py` click through the window. A click
on a child of an `ActionMenu` entry is not reliable in the offscreen window (the press lands on the list under the
menu), so the test calls `add(action)` for it, and clicks the entries that have no children.
