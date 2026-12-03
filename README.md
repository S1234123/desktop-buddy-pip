# Desktop Buddy 🐸

A student project: a tiny Windows desktop pet called **Pip**, a pixel-art frog who lives on top of your windows.
Built with Python and Tkinter.

<p align="center">
  <img src="docs/images/pip-menu.png" alt="Pip saying hi next to the right-click menu" width="320">
</p>

## Features

- Pip blinks, hops, dances, catches flies and falls asleep when left alone
- Reacts to clicks, dragging and your cursor
- Play fetch: throw the ball and Pip chases it
- Wardrobe with hats, outfits, colours, effects and balls, unlocked through achievements
- Settings for how often Pip hops, talks and sleeps
- Menus and windows change colour to match Pip

## Screenshots

### Fetch

<img src="docs/images/fetch.png" alt="Pip sitting next to a red ball" width="240">

### Wardrobe

<img src="docs/images/wardrobe.png" alt="Wardrobe window with a preview of Pip wearing a beanie and bow tie" width="600">

### Settings

<img src="docs/images/settings.png" alt="Settings window in the blue theme" width="400">

## Running it

You need Windows and Python 3.10+.

```bash
python main.py
```

No installs are needed. Pillow (`pip install -r requirements.txt`) is only for adding your own sprite art.

You can also download the `.exe` from the repo's Releases page, if a release has been published.
It isn't code-signed, so Windows may warn you the first time ("More info" → "Run anyway").

## Controls

| Action | What happens |
| --- | --- |
| Left-click | Pet Pip |
| Drag | Pick Pip up and move them |
| Right-click | Open the menu (feed, talk, play, customise, settings, hide, quit) |
| Menu → Play, then drag and release the ball | Play fetch |

## How it works

- `main.py` starts the app, and the code is in `desktop_buddy/`
- A single Tkinter `after()` loop drives everything
- A state machine (`behavior.py`) decides what Pip does, and `animation.py` plays one animation at a time by priority
- The window is transparent and always on top, with a few Windows API calls through `ctypes` (`winapi.py`)
- All the pixel art is drawn in code
- Progress and settings are saved as JSON in `data/`

## Development

Run the tests:

```bash
python -m unittest discover -s tests -t .
```

Set `DESKTOP_BUDDY_FAST=1` to make timers 5x faster, or `DESKTOP_BUDDY_DEBUG=1` to see log messages.

Publishing a GitHub Release runs a workflow that tests the app, builds the `.exe` and attaches it to the release.

## Known limitations

- Windows only
- No tray icon, so **Hide** only hides Pip for 60 seconds
- Pip stays on one monitor
- Pip's screen position isn't saved between runs
- The art is placeholder art for now
