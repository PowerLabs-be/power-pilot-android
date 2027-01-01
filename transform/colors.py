"""The blue of Home Assistant, and our teal for it. apply.py replaces it.

The web interface has the same colors, in power-pilot-frontend. Each teal has the
hue of our logo and is as bright as its blue, so texts stay as easy to read. Only
03A9F4 gets a darker one: that of the buttons on the newer screens.

Blue that means something stays, such as a box with information. So do the lists
with all kinds of blue that no screen uses.
"""

# Exactly as Home Assistant writes them
TEAL_FOR = {
    # The newer screens: Primary05 to Primary95
    "001721": "001815",
    "002E3E": "00302A",
    "004156": "00443C",
    "006787": "006B60",
    "009AC7": "00A090",
    "18BCF2": "00C4B0",
    "37C8FD": "29D0BC",
    "7BD4FB": "78DACA",
    "B9E6FC": "B8E9E0",
    "DFF3FC": "DFF4F0",
    "EFF9FE": "EFFAF7",
    # The older screens, the settings and the notifications
    "03A9F4": "00A090",
    "0288D1": "009283",
    # A sensor that is on: the icon, and the bar at the top in light and dark
    "44739e": "297c70",
    "e0f5fe": "e0f6f2",
    "192d36": "182e2b",
    # The palest and darkest parts of the drawings for the first start
    "C1F5FB": "C6F5EC",
    "E3F5FB": "E4F6F2",
    "04192A": "001C18",
    "111E39": "00241F",
}
# How often they are in each file, so a change by Home Assistant stops the build
_DRAWING = "app/src/main/res/drawable"
FILES = {
    "common/src/main/kotlin/io/homeassistant/companion/android/common/compose/theme/"
    "HAColors.kt": {
        "001721": 1,
        "002E3E": 1,
        "004156": 1,
        "006787": 1,
        "009AC7": 1,
        "18BCF2": 1,
        # Brand60 to Brand95 have the same ones
        "37C8FD": 2,
        "7BD4FB": 2,
        "B9E6FC": 2,
        "DFF3FC": 2,
        "EFF9FE": 2,
    },
    "app/src/main/kotlin/io/homeassistant/companion/android/util/compose/Theme.kt": {
        "03A9F4": 1,
        "0288D1": 1,
    },
    "common/src/main/res/values/colors.xml": {
        "03A9F4": 4,
        "0288D1": 1,
        "44739e": 1,
        "e0f5fe": 1,
    },
    "common/src/main/res/values-night/colors.xml": {"192d36": 1},
    f"{_DRAWING}/ic_location_secure.xml": {"03A9F4": 5, "C1F5FB": 4, "E3F5FB": 1},
    f"{_DRAWING}/ic_location_tracking.xml": {"03A9F4": 3, "C1F5FB": 2, "E3F5FB": 1},
    f"{_DRAWING}/ic_manual_server.xml": {"03A9F4": 13, "C1F5FB": 12, "E3F5FB": 1},
    f"{_DRAWING}/ic_name_tag.xml": {"03A9F4": 3, "C1F5FB": 2, "E3F5FB": 1},
    f"{_DRAWING}/ic_no_remote.xml": {"03A9F4": 5, "C1F5FB": 3, "E3F5FB": 2},
    f"{_DRAWING}-night/ic_location_secure.xml": {"03A9F4": 5, "04192A": 4, "111E39": 1},
    f"{_DRAWING}-night/ic_location_tracking.xml": {"03A9F4": 3, "04192A": 3},
    f"{_DRAWING}-night/ic_manual_server.xml": {"03A9F4": 13, "04192A": 13, "111E39": 1},
    f"{_DRAWING}-night/ic_name_tag.xml": {"03A9F4": 3, "04192A": 2, "111E39": 1},
    f"{_DRAWING}-night/ic_no_remote.xml": {"03A9F4": 5, "04192A": 4, "111E39": 1},
}
