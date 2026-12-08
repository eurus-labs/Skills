# Copyright (C) 2022 Nightjar Press
# This program is free software: you can redistribute it and/or modify it under the terms of the GNU General
# Public License as published by the Free Software Foundation, either version 3 of the License, or (at your
# option) any later version.
"""Shelf label text."""


def shelf_label(aisle, bay, level):
    """A label such as `A-07-3` for aisle `A`, bay 7, level 3."""
    if bay < 1 or level < 1:
        raise ValueError("bay and level start at 1")
    return "%s-%02d-%d" % (aisle.upper(), bay, level)


def parse_label(label):
    """The `(aisle, bay, level)` of a label made by `shelf_label`."""
    aisle, bay, level = label.split("-")
    return aisle, int(bay), int(level)
