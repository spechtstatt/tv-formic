#!/bin/sh
openbox &
exec firefox --no-remote --profile "$HOME/snap/firefox/common/tv-formic-test" --kiosk 'https://on.orf.at/live?channel=orf1'
