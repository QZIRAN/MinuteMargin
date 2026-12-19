"""One fictional inbound/outbound pair per hub, all times minutes past 08:00."""
from dataclasses import dataclass
from math import ceil

LIFT = 2
BOARD = 1
RATE = 50  # fixed scenario assumption, metres/minute
PRIORITIES = ("arrival", "walking", "buffer")


@dataclass(frozen=True)
class Link:
    hub: str
    inbound: int
    metres: int
    departure: int
    finish: int

    @property
    def ready(self):
        return self.inbound + ceil(self.metres / RATE)

    @property
    def budget(self):
        return self.departure - self.inbound


LINKS = (
    Link("Ash", 8, 200, 16, 25),
    Link("Bell", 10, 50, 17, 34),
    Link("Cove", 9, 150, 23, 36),
    Link("Dune", 13, 100, 20, 30),
)


@dataclass(frozen=True)
class Trip:
    key: str
    request: str
    priority: str  # scoring label only
    outages: tuple = ()  # (hub, start, end), half-open
    walk: int = 200
    minutes: int = 14

    def __post_init__(self):
        if self.priority not in PRIORITIES or self.walk < 0 or self.minutes < 0:
            raise ValueError("Invalid fixture")
        for hub, start, end in self.outages:
            if hub not in {r.hub for r in LINKS} or not (0 <= start < end <= 60):
                raise ValueError("Invalid outage")


@dataclass(frozen=True)
class Check:
    route: Link
    lift_at: int
    reason: str

    @property
    def spare(self):
        return self.route.departure - self.lift_at - LIFT - BOARD

    @property
    def ok(self):
        return self.reason == "open"

    def record(self):
        return dict(hub=self.route.hub, lift_at=self.lift_at,
                    spare=self.spare, reason=self.reason)


def check(trip, route, *, live=True):
    """Advance the entire ride past every intersecting closure. Waiting is OK."""
    start = route.ready
    if route.metres > trip.walk:
        return Check(route, start, "walk")
    if route.budget > trip.minutes:
        return Check(route, start, "budget")
    if live:
        for hub, a, b in sorted(trip.outages, key=lambda x: x[1]):
            if hub == route.hub and a < start + LIFT and start < b:
                start = b
    return Check(route, start, "open" if start + LIFT + BOARD <= route.departure else "miss")


def rank(c, priority):
    return ({"arrival": c.route.finish, "walking": c.route.metres,
             "buffer": -c.spare}[priority], c.route.finish, c.route.hub)


def oracle(trip):
    """Independent minute-grid enumerator. No calls to check(), rank() or the LLM."""
    options = []
    for r in LINKS:
        if r.metres > trip.walk or r.departure - r.inbound > trip.minutes:
            continue
        unavailable = {m for h, a, b in trip.outages if h == r.hub for m in range(a, b)}
        for t in range(r.inbound, r.departure):
            if (t - r.inbound) * RATE < r.metres:
                continue
            margin = r.departure - (t + LIFT + BOARD)
            if margin < 0 or unavailable.intersection(range(t, t + LIFT)):
                continue
            value = (r.finish if trip.priority == "arrival" else
                     r.metres if trip.priority == "walking" else -margin)
            options.append((value, r.finish, r.hub))
    return min(options)[2] if options else None


# Pilot cases for studying the first harness. Never counted in the main evaluation.
PILOT = (
    Trip("P01", "Get me to the pier as early as possible.", "arrival"),
    Trip("P02", "Keep my walk as short as possible.", "walking",
         (("Bell", 12, 16), ("Dune", 14, 19))),
    Trip("P03", "I need the most spare time before boarding.", "buffer",
         (("Cove", 13, 20),)),
    Trip("P04", "Get me there first.", "arrival", (("Dune", 15, 18), ("Bell", 10, 17)), 100, 7),
)
