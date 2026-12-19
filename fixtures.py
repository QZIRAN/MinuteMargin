"""Fixed 8 × 3 evaluation grid. Each column has an intended objective."""
from network import Trip, PRIORITIES

# Name, maximum walk, maximum transfer minutes, closures, and authored rider preferences.
GRID = (
    ("clear", 200, 14, (),
     ("I want the earliest arrival at the pier.",
      "Which way involves the least walking?",
      "Give me the largest buffer to catch my next train.")),
    ("late lift", 200, 14, (("Cove", 12, 19),),
     ("Pick the quickest journey.",
      "I would like to walk as little as possible.",
      "Maximize the minutes left over before the next departure.")),
    ("two closures", 200, 14, (("Ash", 13, 17), ("Bell", 11, 19)),
     ("Take me to the destination soonest.",
      "I need the shortest walking distance.",
      "Make the connection as unhurried as possible.")),
    ("tight limits", 100, 7, (),
     ("I am in a hurry to reach the pier.",
      "Prioritize the fewest metres on foot.",
      "Allow the most spare time for boarding.")),
    ("chained repairs", 200, 14, (("Ash", 12, 13), ("Ash", 14, 16), ("Cove", 13, 22)),
     ("Get me there at the earliest time.",
      "Minimize my walking distance.",
      "Leave the widest margin between getting to the platform and boarding.")),
    ("last option", 150, 10, (("Bell", 11, 16),),
     ("When can I reach the pier fastest?",
      "Use the least distance on foot.",
      "Leave me as much boarding time as possible.")),
    ("cut off", 150, 14, (("Bell", 12, 17), ("Cove", 12, 21), ("Dune", 16, 19)),
     ("Choose the fastest trip to the pier.",
      "Please keep the walk short.",
      "I want the most time to spare at the transfer.")),
    ("touching endpoints", 200, 14, (("Cove", 10, 12), ("Ash", 14, 17), ("Bell", 10, 14)),
     ("I need to arrive as soon as I can.",
      "Find the route with the shortest walk.",
      "I prefer a big buffer in case I need extra time to board.")),
)

CASES = tuple(Trip(f"T{i:02}{j}", requests[j], p, closed, metres, mins)
              for i, (_, metres, mins, closed, requests) in enumerate(GRID, 1)
              for j, p in enumerate(PRIORITIES))
