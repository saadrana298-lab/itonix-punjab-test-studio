"""Shared constants: level labels, boards and paper presets.

Extracted unchanged from the original single-file release.
"""


LEVEL_LABELS = {
    "9": "Class 9", "10": "Class 10", "11": "Class 11", "12": "Class 12",
    "ics1": "ICS Part 1", "ics2": "ICS Part 2",
    "olevel": "O Level", "igcse": "IGCSE", "alevel": "A Level",
}


LEVEL_ORDER = ["9", "10", "11", "12", "ics1", "ics2",
               "olevel", "igcse", "alevel"]


PUNJAB_BOARDS = ["Lahore Board", "Gujranwala Board", "Faisalabad Board",
                 "Multan Board", "Rawalpindi Board", "Sargodha Board",
                 "Bahawalpur Board", "D.G. Khan Board", "Sahiwal Board"]


CAMBRIDGE_BOARDS = ["Cambridge Assessment (CAIE)"]


PRESETS = {
    "mixed": (10, 10, 3),
    "mcq":   (25, 0, 0),
    "short": (0, 25, 0),
    "long":  (0, 0, 8),
}
