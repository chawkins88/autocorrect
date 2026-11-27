Phone AutoCorrect for Windows
=============================

Phone-style autocorrect in every app.

INSTALL
  1. You need Python 3 (free): https://www.python.org/downloads/
     When installing, tick "Add python.exe to PATH".
  2. Double-click install.bat. It starts right away and every time you sign in.

WHAT IT DOES
  - When you finish a word and it isn't a real word, it's swapped for the closest
    real word (about 59,000 known typos, plus a smart guesser for the rest).
  - When you end a sentence (. ! ?) or press Enter, it proofreads the whole
    sentence again: misspelled words, "should of" -> "should have",
    "a app" -> "an app", your/you're, their/there, commas, a capital letter,
    spacing ("hi,how" -> "hi, how"), "i" -> "I", and a question mark on questions.
  - It leaves alone: links, emails, numbers, names, ALL CAPS, slang like lol/idk,
    and anything typed without a space (passwords, search terms).

KEYS
  Shift+Backspace  right after a fix: change it back (and it remembers)
  Ctrl+Alt+A       pause / resume
  Ctrl+Alt+X       turn it off (or back on) for the app you're in
  Ctrl+Alt+Q       quit

IT LEARNS
  - Fix a word by hand ("ut" -> "it") and it does it for you next time.
  - It notices the kinds of typos you make most and favours those guesses.
  Files: learned.txt, learned-fixes.txt, typing-habits.txt - delete a line to forget it.

IT STAYS OFF
  In fullscreen apps and games, and the apps in skip-apps-windows.txt
  (terminals, code editors, password managers, game launchers).

FILES
  Installed to %LOCALAPPDATA%\PhoneAutoCorrect. log.txt shows what it's doing.
  uninstall.bat stops it and removes it from startup.

Assumes a US keyboard layout.
