"""Control-window skin names and their substitutions for the original QSS palette."""

DEFAULT_UI_SKIN = "daedalus"

UI_SKIN_NAMES: dict[str, str] = {
    "daedalus": "Daedalus",
    "violet": "Midnight Violet",
    "ember": "Ember",
    "ocean": "Ocean",
    "graphite": "Graphite",
}

# Colors used for blackout, warnings, and output artwork are deliberately unchanged.
UI_SKIN_COLORS: dict[str, dict[str, str]] = {
    "daedalus": {},
    "violet": {
        "#0B0F17": "#110E1B", "#141B27": "#1D192C",
        "#080B12": "#0C0914", "#253042": "#39314D",
        "#1A2332": "#282239", "#222F44": "#372E4E",
        "#3C5373": "#625276", "#101826": "#211A30",
        "#0E1420": "#171222", "#1E2838": "#30283E",
        "#0D3347": "#41305B", "#0D3A52": "#4A3566",
        "#E8EEF5": "#F1EBFA", "#9AA8BC": "#BFB1CE",
        "#00E5FF": "#D2A6FF", "#E0249A": "#FF80C8",
    },
    "ember": {
        "#0B0F17": "#19100E", "#141B27": "#2A1C18",
        "#080B12": "#110A09", "#253042": "#4B332B",
        "#1A2332": "#35241E", "#222F44": "#493027",
        "#3C5373": "#785140", "#101826": "#291A16",
        "#0E1420": "#211512", "#1E2838": "#3D2922",
        "#0D3347": "#603622", "#0D3A52": "#693C26",
        "#E8EEF5": "#FFF0E7", "#9AA8BC": "#D1B4A5",
        "#00E5FF": "#FFB46A", "#E0249A": "#FF8290",
    },
    "ocean": {
        "#0B0F17": "#071719", "#141B27": "#102729",
        "#080B12": "#061012", "#253042": "#284446",
        "#1A2332": "#173235", "#222F44": "#204448",
        "#3C5373": "#42686A", "#101826": "#102D2E",
        "#0E1420": "#0B2022", "#1E2838": "#1B393B",
        "#0D3347": "#164942", "#0D3A52": "#1A514A",
        "#E8EEF5": "#E5F5F1", "#9AA8BC": "#A5C5C0",
        "#00E5FF": "#76E5BF", "#E0249A": "#75BEFF",
    },
    "graphite": {
        "#0B0F17": "#111315", "#141B27": "#202327",
        "#080B12": "#090B0D", "#253042": "#3A4045",
        "#1A2332": "#2A2F33", "#222F44": "#383F44",
        "#3C5373": "#657078", "#101826": "#242A2E",
        "#0E1420": "#191D20", "#1E2838": "#31373B",
        "#0D3347": "#3B4B54", "#0D3A52": "#41545E",
        "#E8EEF5": "#F1F4F5", "#9AA8BC": "#B8C2C7",
        "#00E5FF": "#A9D7EE", "#E0249A": "#DAB9F1",
    },
}
