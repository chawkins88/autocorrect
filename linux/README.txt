PHONE AUTOCORRECT for Kubuntu / KDE Plasma (Wayland)
====================================================

INSTALL
1. Extract this folder anywhere (e.g. Downloads).
2. Right-click inside the folder -> Open Terminal Here, then run:
       bash install.sh
   It asks for your password once.
3. Log out and log back in. A "Phone AutoCorrect is on" notification pops up.
   From then on it starts by itself every time you log in. Only one copy ever
   runs - starting it again closes the old one.

USING IT
- Just type. Misspelled words are fixed when you hit space or punctuation.
- Sentences get cleaned up when you end them (. ! ?) or press Enter:
  "what time is it" -> "What time is it?", "yeah i know" -> "Yeah, I know",
  "a app" -> "an app", "should of" -> "should have", "your welcome" -> "you're welcome".
- Mixed-up words get fixed too: "you name" -> "your name", "there house" -> "their house",
  "you no what i mean" -> "you know what i mean", "and than" -> "and then", "to much" -> "too much",
  "loose the game" -> "lose the game", "turn of the lights" -> "turn off the lights".
- Shift+Backspace right after a fix = change it back (it won't change that word again).
- It learns from you: fix a word yourself (ut -> it) and it does it for you next time.
- Ctrl+Alt+A = pause / resume
- Ctrl+Alt+X = turn it off (or back on) for the app you're in
- Ctrl+Alt+Q = quit until next login
- It stays off in fullscreen apps, terminals, code editors, password managers and
  Steam/Proton games (skip-apps.txt).

CONTROL IT FROM A TERMINAL
  systemctl --user stop phone-autocorrect       stop it
  systemctl --user start phone-autocorrect      start it
  systemctl --user restart phone-autocorrect    restart (after changing settings or files)
  journalctl --user -u phone-autocorrect -f     see what it's doing

FILES (in ~/.local/share/phone-autocorrect)
- phone_autocorrect.py   the program - settings are at the top (open with Kate)
- learned-fixes.txt      fixes it learned from you - delete a line to forget one
- learned.txt            words it leaves alone
- skip-apps.txt          apps where it stays off (window class names, * = wildcard)

GOOD TO KNOW
- Assumes a US keyboard layout.
- Install adds your user to the "input" group so it can read the keyboard. That
  also lets other programs you run read it, so only install apps you trust.
- If anything ever goes wrong with typing: press Ctrl+Alt+Q, or run
  "systemctl --user stop phone-autocorrect". It also lets go of the keyboard on its
  own if it ever gets stuck.
- To remove it: bash uninstall.sh
