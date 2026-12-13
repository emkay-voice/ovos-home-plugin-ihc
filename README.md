# <img src='https://raw.githubusercontent.com/emkay-voice/ovos-home-plugin-ihc/main/icon.png' card_color='#003070' width='50' height='50' style='vertical-align:bottom'/> ovos-home-plugin-ihc

[LK IHC](https://www.lk.dk) as one brand of the one home for OpenVoiceOS, [ovos-PHAL-plugin-home](https://github.com/emkay-voice/ovos-PHAL-plugin-home): the lights, outlets and sensors of an IHC installation – found in so many Danish houses – with the project's own rooms.

Made for [Emkay](https://emkay.ai), and works on any OVOS with the home plugin.

**All in the house.** The IHC controller's own API on the LAN, through [ihcsdk](https://github.com/dingusdk/PythonIhcSdk) – the library Home Assistant's IHC integration uses – with the controller's notifications when something changes.

## Connecting

On the control panel's page **Home**, in the form **Connect a brand**: choose LK IHC and fill in the controller's address (`192.168.1.3`), and the user and password you use in IHC Visual. They are kept in the house, never in `mycroft.conf`.

## What comes along

The brand reads the project on the controller – the one you made in IHC Visual:

| IHC | The home |
|---|---|
| groups | rooms, merged with other brands' rooms of the same name |
| wireless and RS485 dimmers | lights: on/off and brightness |
| wireless relays, dataline lamp outlets | lights: on/off |
| plug outlets, universal relays | outlets: on/off |
| temperature, humidity and lux sensors | readings |
| magnet contacts | open/closed, with events |
| PIR sensors | movement, with events |
| smoke and leak detectors | smoke and leak – alarms, said on every Emkay |

A product's *position* (or note) in the project is its name – "Loftlampe", "Over spisebordet" – which you can rename on the page **Home**.

Which LK product is what follows Home Assistant's IHC integration (its `ihc_auto_setup.yaml`). Products that aren't in that list – and buttons and functions in the project – don't come along.

## Tested

Against a project and notifications as the controller gives them, in the tests – not yet against a controller of our own. Reports from real IHC houses are very welcome in the issues.

## Questions and ideas

Ask, share an idea or show what you made in [Smart home](https://github.com/orgs/emkay-voice/discussions/categories/smart-home) in Emkay's discussions – reading needs no account. Something that doesn't work goes in this repo's [issues](https://github.com/emkay-voice/ovos-home-plugin-ihc/issues).

## License

Apache-2.0. Made by [emkay-voice](https://github.com/emkay-voice), maintained by Andreas Lorensen. The product table comes from Home Assistant's IHC integration (Apache-2.0).

The IHC logo is a trademark of Lauritz Knudsen (Schneider Electric). It is shown only to say what this plugin works with, taken from [Home Assistant's brands](https://github.com/home-assistant/brands); this plugin is not made or endorsed by them.
