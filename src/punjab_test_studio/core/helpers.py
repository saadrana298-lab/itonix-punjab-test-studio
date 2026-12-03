"""Small shared helpers used across the core package."""

import random


def ri(min_v, max_v):
    """Random integer, dono ends shamil (JS ri jaisa)."""
    return random.randint(min_v, max_v)


def pick_r(arr):
    return arr[random.randrange(len(arr))]


def shuffled(arr):
    a = list(arr)
    random.shuffle(a)
    return a


def base_subject(subject):
    if subject == "English Language":
        return "English"
    if subject == "Islamiyat":
        return "Islamiat"
    return subject


def is_maths_like(subject):
    return base_subject(subject) in ("Mathematics", "Statistics")


def is_urdu_bank(subject):
    return base_subject(subject) in ("Urdu", "Islamiat")
