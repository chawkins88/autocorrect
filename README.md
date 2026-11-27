# Phone AutoCorrect

Phone-style autocorrect for every app on your computer, for **Linux (KDE Plasma on Wayland)** and **Windows**.

- **Fixes words as you type.** When you finish a word and it isn't a real word, it's swapped for the closest one. It knows about 59,000 common typos and has a keyboard-aware guesser for the rest.
- **Proofreads each sentence when it ends** (`.` `!` `?` or Enter): misspellings, `should of` → `should have`, `a app` → `an app`, your/you're, their/there, commas, a capital letter, spacing (`hi,how` → `hi, how`), `i` → `I`, and a question mark on questions.
- **Learns from you.** Fix a word by hand and it does it for you next time. It also notices which kinds of typo you make most.
- **Stays out of the way.** It leaves links, emails, numbers, names, ALL CAPS, slang (lol, idk, ngl…) and single words like passwords alone. It's off in fullscreen games, terminals, code editors and password managers.

| Key | What it does |
|---|---|
| Shift+Backspace | Right after a fix: change it back (and remember) |
| Ctrl+Alt+A | Pause / resume |
| Ctrl+Alt+X | Turn it off or on for the app you're in |
| Ctrl+Alt+Q | Quit |

## Install

**Linux (Kubuntu / KDE Plasma, Wayland):** open a terminal in [`linux/`](linux), run `bash install.sh`, then restart. See [linux/README.txt](linux/README.txt).

**Windows 10/11:** install [Python 3](https://www.python.org/downloads/) (tick "Add python.exe to PATH"), then double-click [`windows/install.bat`](windows). See [windows/README.txt](windows/README.txt).

Both versions assume a US QWERTY keyboard layout.

## How it works

- `phone_autocorrect.py` holds the shared spelling and sentence code, plus the Linux keyboard layer: it reads the keyboard through evdev, types through a uinput virtual keyboard, and uses a small KWin script to see which app is in front.
- `windows/phone_autocorrect_windows.py` is the Windows keyboard layer: a low-level keyboard hook and SendInput, using only the Python standard library. It imports the shared code from `phone_autocorrect.py`.
- `words.txt` holds the word list (ranked by how common each word is), the known words and the typo → fix list.

## Word list sources

The typo → fix list combines:
- [Wikipedia: Lists of common misspellings](https://en.wikipedia.org/wiki/Wikipedia:Lists_of_common_misspellings/For_machines) (CC BY-SA)
- [codespell](https://github.com/codespell-project/codespell) dictionary (CC BY-SA 3.0)
- Aramaki's Twitter typo corpus (2010)

Entries were filtered: a typo that's also a real word, a typo with more than one possible fix, or a typo under 3 letters was dropped.
