#!/bin/bash
# Phone AutoCorrect for KDE Plasma (Wayland) - installer
set -e
cd "$(dirname "$0")"
DIR="$HOME/.local/share/phone-autocorrect"
UNIT="$HOME/.config/systemd/user/phone-autocorrect.service"

echo "== Phone AutoCorrect installer =="
echo "This needs your password once to install 3 packages and allow keyboard access."
echo

echo "1/4  Installing python3-evdev, python3-dbus, python3-gi..."
sudo apt-get update -qq
sudo apt-get install -y python3-evdev python3-dbus python3-gi

echo "2/4  Allowing your user to read the keyboard and use a virtual keyboard..."
sudo usermod -aG input "$USER"
echo 'KERNEL=="uinput", GROUP="input", MODE="0660", OPTIONS+="static_node=uinput"' \
    | sudo tee /etc/udev/rules.d/80-phone-autocorrect-uinput.rules >/dev/null
echo uinput | sudo tee /etc/modules-load.d/phone-autocorrect-uinput.conf >/dev/null
sudo modprobe uinput
sudo udevadm control --reload-rules
sudo udevadm trigger --subsystem-match=misc --action=change || true

echo "3/4  Copying files to $DIR ..."
systemctl --user stop phone-autocorrect.service 2>/dev/null || true
mkdir -p "$DIR"
cp phone_autocorrect.py words.txt README.txt "$DIR"/
chmod +x "$DIR/phone_autocorrect.py"

echo "4/4  Starting it automatically when you log in..."
mkdir -p "$(dirname "$UNIT")"
cat > "$UNIT" <<UNITEOF
[Unit]
Description=Phone AutoCorrect
After=graphical-session.target
PartOf=graphical-session.target

[Service]
ExecStart=/usr/bin/python3 %h/.local/share/phone-autocorrect/phone_autocorrect.py
Restart=on-failure
RestartSec=3

[Install]
WantedBy=graphical-session.target
UNITEOF
systemctl --user daemon-reload
systemctl --user enable phone-autocorrect.service

echo
echo "Done! Log out and log back in (or restart) once - after that it starts on its own."
echo "You'll see a 'Phone AutoCorrect is on' notification."
