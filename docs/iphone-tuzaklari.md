# iPhone traps

What Ulak learned about running a web app on an iPhone, from numbers read off the phone itself. Each entry says where it was measured and when. What was not measured is listed at the end and is not to be read as fact.

All measurements are from one phone: an iPhone whose screen is 844 pt tall, in portrait, in November 2026.

## How a number gets here

Three guesses at the keyboard layout were wrong before the first measurement was taken. The rule since then: no third blind fix. The phone reports, then the code changes.

- Open the app with `?debug=1`, or tap six times quickly anywhere on the screen you want measured. A strip shows the live numbers for that screen: viewport, safe areas, where the boxes sit, what overflows sideways, script errors.
- "send report" on the strip posts them to the machine as a text file under `.state/uploads/`. It does not go into any conversation.
- For pixels, take a screenshot on the phone and attach it with the paperclip. It lands in the same folder.

## Keyboard and viewport

| Finding | Where | When |
|---|---|---|
| In a Safari tab `visualViewport.height` already ends above the URL pill and the `^ v ✓` bar. With the keyboard up it read 362, with `offsetTop` 0. Holding back another 52 px for the bar left a 52 px gap. | Safari tab | 20.11 |
| The page starts 47 px below the top of the screen, under the status bar. | Safari tab | 20.11 |
| In the home-screen app the top safe-area inset read 0 at load and 47 px later. Read once at start-up, it is wrong. | Home-screen app | 27.11 |
| A home-screen app that draws under the status bar came out short at the bottom by the height of the top inset. | Home-screen app | 27.11 |
| The keyboard took 396 px (844 to 448). | Home-screen app | 29.11 |
| Focus had already left the text field while the keyboard was still up. "A text field has focus" cannot be the test for the keyboard going down. | Home-screen app | 29.11 |

What the code does with this (`web/app.js`, "keep the composer above the iOS keyboard"):

- The app's height is `visualViewport.height`, with nothing subtracted.
- The keyboard-closed height is the tallest viewport seen at the current width. Turning the phone starts a new one.
- The keyboard counts as up once more than 150 px is lost while a text field has focus, and as down once less than 100 px is lost. Coming down does not ask about focus.
- The top inset is read again on every fit.

## Looks

- A `linear-gradient` fade at the top or bottom edge shows as visible bands on the phone. Edges use a flat ground or a line. Seen on the phone.
- A view is checked as the installed app, not as a tab: status bar and bottom safe area included, at 390 px.
- At 320 px with the limit ring showing, the title row has 94 px left for text. The most important part goes first, because the end is what gets cut.
- A label that fits with 0 px to spare on the development machine overflows elsewhere. "Everything" fitted its button locally and did not in CI, whose font is wider. Narrow-width tests leave room.

## Notifications

- When the app is open and visible, the service worker shows no notification for a push. The subscription was still alive after this was tried on the phone, so Ulak kept it that way.
- A notification appears on the lock screen as shown in [the lock-screen capture](screenshots/lock-screen.png) (taken on the phone, 29.11, cropped to the card).

## Not measured

Written into the code on someone else's word, or not yet seen on the phone:

- iOS keeping every notification whatever its `tag`. The service worker closes a session's older notifications itself because other projects report this. Two notifications from one session have not yet been watched on our phone.
- The canvas size limit behind the 4096 px cap when a photo is redrawn to drop its location.
- Apple refusing a push `Topic` of certain lengths. The topic is a fixed-length digest for that reason; no refusal was observed here.
- `innerHeight` shrinking with the keyboard in the home-screen app. The code avoids it as the keyboard-closed height on a note whose date and numbers were not kept.
- The keyboard in landscape, on an iPad, or with a hardware keyboard attached.
- The home-screen app's bottom gap on phones with a different top inset.
- Reading the page from a Mac over USB (Web Inspector). The debug strip has been enough so far.
