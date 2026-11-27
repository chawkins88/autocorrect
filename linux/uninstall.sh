#!/bin/bash
# Phone AutoCorrect - remove everything
DIR="$HOME/.local/share/phone-autocorrect"
systemctl --user disable --now phone-autocorrect.service 2>/dev/null
rm -f "$HOME/.config/systemd/user/phone-autocorrect.service"
systemctl --user daemon-reload
read -r -p "Also delete the words it learned from you? [y/N] " a
if [[ "$a" =~ ^[Yy] ]]; then rm -rf "$DIR"; else rm -f "$DIR"/phone_autocorrect.py "$DIR"/words.txt "$DIR"/kwin-active-window.js; fi
sudo rm -f /etc/udev/rules.d/80-phone-autocorrect-uinput.rules /etc/modules-load.d/phone-autocorrect-uinput.conf
sudo udevadm control --reload-rules
read -r -p "Remove your user from the 'input' group too? (say no if another app needs it) [y/N] " b
if [[ "$b" =~ ^[Yy] ]]; then sudo gpasswd -d "$USER" input; fi
echo "Removed. Log out and back in to finish."
