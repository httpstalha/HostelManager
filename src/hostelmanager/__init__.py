"""HostelManager — offline-first hostel management for Pakistani student hostels."""

from .models import Allocation, Hostel, Preferences, Room, Student, WaitlistEntry, compatibility_score

__version__ = "0.1.0"
__all__ = [
    "Allocation",
    "Hostel",
    "Preferences",
    "Room",
    "Student",
    "WaitlistEntry",
    "compatibility_score",
    "__version__",
]
