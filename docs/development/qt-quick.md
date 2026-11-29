# Writing QML

What we learned while building the window in Qt Quick, as rules for the next change. The rules of the design (our
controls only, everything moves, lists change row by row, no popup windows) are in
[The GUI in Qt Quick](design/qml.md#rules); how the parts fit together is in [GUI](architecture/gui.md). This page is
about writing a QML file so that it is fast, easy to read and doesn't break in ways a test can't see.

## Build only what shows

Building items is what makes a page slow, not Python. When the page Channels opened the first time, it built about
5,300 items in 570 ms, of which Python took 30 ms. Most of those items never showed: help texts of hidden details, reset
buttons of options without a value, menus that were closed.

What some items cost to build (400 of each, on a fast machine):

| Item | Time |
|---|---|
| `Text` | 19 ms |
| an inactive `Loader` | 11 ms |
| a hidden `Item` with a `Label` | 41 ms |
| `Label` with `Text.StyledText` | 110 ms |
| `Button` | 114 ms |
| `Label` with `Text.RichText` | 248 ms |

So:

- **A part that comes and goes is a `Reveal`.** `Reveal` builds its content the first time it shows, and keeps it
  after, so it can shrink and fade away again. A detail that never shows costs nothing.
- **A control that shows only sometimes waits for it.** The reset button of an option is built when the option first
  has a value to reset. Put such a control in a `Loader` whose `active` turns true when it is first needed.
- **A hidden item still costs.** `visible: false` hides an item, but Qt still goes through it, for example on every
  change of the window's size. A page or form that is kept while another one shows is a `KeptLoader`: it takes its
  item out of the tree of items while it is hidden. That made resizing the window go from up to 290 ms per step to
  about 6 ms.
- **Rich text only where it is needed.** `Text.RichText` builds a whole text document per text. Help texts need it
  (code in a monospace font, the chip of a default); a plain label doesn't. `Text.StyledText` has no monospace font,
  so it is no replacement for help.

## Big things build over several frames

A page or a form that is still big after the rules above is built over several frames: `KeptLoader` sets
`asynchronous: true`. The window keeps drawing and taking input while it builds. The total time stays about the same,
but the window never stands still for long: opening the page Channels took 190 ms in one block before, and now takes
blocks of at most 20 ms.

- **A placeholder while it builds.** A `KeptLoader` with a `placeholder` (a `Skeleton`: quiet bars in the shape of
  what comes) shows it while the content builds, with a wave that runs down its rows (`Theme.pulse`), so it is plain
  that something is on its way. The placeholder only appears when the build takes longer than
  `Theme.placeholderDelay` (100 ms), so a fast build never flashes it. Then it fades out and the content fades in.
- **Wait for the item, never for a time.** Code that reaches into a page or form right after opening it (focus a
  field, scroll to a row) waits for the Loader's `loaded` signal, or keeps the request until the item asks for it
  (`Form.takeReveal()`). Never `Qt.callLater` or a timer that waits "long enough".
- **What a Loader builds is in the window while it builds.** A Loader puts its item into the window before the
  build is done and before its `item` is set; the parts in it that are built over several frames come after the
  Loader is `Ready`. `KeptLoader` keeps its Loader invisible until nothing is built any more (`Building.busy`), so a
  page never shows half of itself. A part built over several frames is out of the window until the end: a focus
  given before is lost, so wait for `Window.window` too.
- **Nothing moves while a page builds.** A page or form takes its sizes while it is built and while it appears. If
  they animated, each part would grow from 0 while the page faded in, and the page would look cut off. So every
  `KeptLoader` keeps the window quiet (`Building.quiet`) while it builds and for two frames after its content is
  made, and `ResizeAnimation` takes no time meanwhile. Every animation of a size uses `ResizeAnimation`, so this
  covers every page, form and part, and no page needs code of its own. What changes after that moves as always.
- **A container keeps its height until the new content has one.** A container that takes the height of the
  `KeptLoader` shown (the forms of the page Channels) keeps the height it has until `sized`: the content is made or
  the placeholder shows. Otherwise it is cut to nothing while a fast build runs.
- **Small things stay synchronous.** Building a small item asynchronously only adds a frame of delay.
- **Measure.** `just probe` prints, for each page and form, the total time to open it and the longest time the window
  stood still meanwhile. Run it twice and take the second numbers. A change that makes a page faster says so with
  these numbers.

We measured a `ListView` for the forms too (it builds only the rows in view). Scrolling then built rows while the
user scrolled, and a step of a fast scroll took up to 54 ms. The forms stay a `Column` (see
[GUI](architecture/gui.md#forms)).

## Python decides, QML shows

- **A backend gives complete values.** Every key that QML reads is always there, with a default in Python. No
  `modelData.detail ?? ""` in QML: a missing key is a mistake of the backend, and a guard hides it.
- **No rules in JavaScript.** What a row shows, whether a button is enabled and what a click changes are decided in
  Python, where tests reach them. QML binds to the result.
- **A text that QML shows is made in Python**, including its markup.

## Names that hide others

QML looks a name up in the item itself first, then in the items around it. A name that is already taken hides the
one you meant, without an error at load time:

- **Don't name a property like one of `Item`'s.** A property `states` on an item hides `Item.states`, and `data` or
  `children` break the item. Name it for what it holds: `stateNames`, `backend`.
- **Don't name an `id` like a property of a `Loader`** when content that a Loader builds uses it. The content of a
  `Reveal` or a `KeptLoader` sees the Loader's `item`, `status`, `source`, `active` and `progress` first. An `id:
  status` around a `Reveal` made the box under the inspector of the page Slots show nothing.
- **Inside a `Flow`, `flow` is its direction**, not an `id: flow` outside it.

## Layout

- **Items of a `Menu` come from an `Instantiator`, never a `Repeater`.** A `Menu` keeps a list of its items; the
  items of a `Repeater` leave it in an order of their own when the window closes, and Qt warns that it can't stack
  them. An `Instantiator` inserts and removes them with `insertItem` and `removeItem`.

- **A page brings its own room.** The area of the pages adds no margin: a page starts its first thing (a button, a
  heading, a card) `Theme.space.s` from the rail and from the top, as the first button of the rail. A column that scrolls
  (`SmoothScroll`) ends with `endRoom` after its last thing, so scrolled to the end it doesn't end at the edge.
- **A width from items built over several frames counts them as they come.** `Repeater.itemAt()` is null while the
  item is still built, and a binding that got null never asks again: count `onItemAdded` and read the count in the
  binding.
- **A `Flow` has no implicit width.** Its width is 0 unless you set one, and a `Column` leaves an item of width 0
  out. Give it a width from the outside, or add up its children for a natural width.
- **Positioners skip items of size 0** (`Row`, `Column`, `Flow`): an item that is "there" but has no size takes no
  place and gets no spacing.
- **No `children[i]`, no `parent.x` inside a `Loader` or a `Repeater`.** The parent of a delegate or loaded item is not
  the item you see in the file. Pass what it needs as a property.
- **A size never depends on itself.** A list that asks for `childrenRect.width` while its entries take the width of
  the list depends on its own width: Qt warns of a binding loop, and the list never gets narrower. Ask for the
  `implicitWidth` of the entries instead. The fixture `make_ui` fails a test with a binding loop.
- **An assignment in a handler breaks a binding.** `width = 100` in `onClicked` replaces `width: parent.width` for
  good. Use a state, a `Binding` with `when`, or a property the binding reads.

## Popovers and their buttons

A popover that closes when the user clicks outside it would close and open again when the click lands on its own
button: the press outside closes it, the click on the button opens it. A `Popover` therefore has its button as its
parent (`anchor`), with `closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside |
Popup.CloseOnPressOutsideParent`, and the button calls `toggle()`.

## Tests

- **A test fails on every error QML reports.** A binding that reads a property of `undefined` is only a warning to
  QML: the item shows nothing, and a test that doesn't look at it still passes. The fixture `make_ui` fails every test
  during which QML warns of an error or of a binding loop.
- **Find items by `objectName`**, through `tests/support/quick.py` (`Ui`). `Ui.settle()` waits until nothing is being
  built, and `Ui.click()` waits until the item is in place and can be reached, so a test doesn't race the layout.
- **Animations don't run in tests** (`no_motion`); a test of motion turns it on and waits for the end with
  `ui.wait_until`.
- **Look at it.** `just screenshot` renders the images of the docs; look at `docs/images/gui.png` after every change
  of the look. A test sees an item; only a look sees that it is empty.
- **Measure resizing offscreen.** The window manager ignores a size that a program sets on a window, so a resize
  can't be timed on screen from a test.
