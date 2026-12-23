"""The levels, in play order. Coordinates are screen pixels on the 640x360 screen; keep
things below the HUD band (y > 40). tests/test_slingshot.py proves each one can be cleared
with human timing and that every crystal can be reached.
"""

from pigames.games.slingshot.world import Hazard, Level, Station

LEVELS = (
    Level(
        name="First hop",
        about="Tap to let go. Fly on to the gold station",
        stations=(Station(110, 195, "large"), Station(320, 195), Station(530, 195, exit=True)),
        crystals=((215, 155), (425, 161), (320, 112)),
    ),
    Level(
        name="Switchback",
        about="You circle the way you came in",
        stations=(
            Station(90, 280),
            Station(250, 110, "large"),
            Station(410, 280),
            Station(560, 110, exit=True),
        ),
        crystals=((170, 195), (330, 195), (490, 195)),
    ),
    Level(
        name="Rubble",
        about="Rocks don't move. Go around them",
        stations=(
            Station(90, 195, "large"),
            Station(320, 95),
            Station(320, 295),
            Station(550, 195, exit=True),
        ),
        crystals=((205, 95), (440, 250), (470, 120)),
        hazards=(
            Hazard(200, 195),
            Hazard(320, 160, "pebble"),
            Hazard(320, 230, "pebble"),
            Hazard(440, 195),
        ),
    ),
    Level(
        name="Swing",
        about="Some stations drift. Time your jump",
        stations=(
            Station(90, 195, "large"),
            Station(320, 195, move=(0, 90, 4.0)),
            Station(550, 195, exit=True),
        ),
        crystals=((205, 195), (440, 160), (440, 235)),
        hazards=(Hazard(205, 120), Hazard(205, 270)),
    ),
    Level(
        name="Moons",
        about="Rocks circle the stations. Leave in time",
        stations=(
            Station(100, 270, "large"),
            Station(320, 150, "large"),
            Station(540, 270, exit=True),
        ),
        crystals=((210, 195), (430, 200), (450, 170)),
        hazards=(
            Hazard(100, 200, "pebble", around=0, speed=1.1),
            Hazard(320, 75, around=1, speed=-1.2),
            Hazard(320, 250),
            Hazard(320, 290),
            Hazard(320, 330),
        ),
    ),
    Level(
        name="Patrol",
        about="Drones sweep the gaps. Wait for an opening",
        stations=(Station(90, 195, "large"), Station(330, 195), Station(560, 195, exit=True)),
        crystals=((270, 160), (445, 175), (210, 225)),
        hazards=(
            Hazard(210, 195, "drone", move=(0, 95, 3.0)),
            Hazard(445, 195, "drone", move=(0, 95, 2.4)),
        ),
    ),
    Level(
        name="Long way round",
        about="The gold station is close, but not that way",
        stations=(
            Station(110, 290),
            Station(330, 290, "large"),
            Station(530, 190),
            Station(330, 95, "large"),
            Station(110, 95, exit=True),
        ),
        crystals=((440, 290), (440, 95), (230, 130)),
        hazards=(*(Hazard(x, 192) for x in range(20, 240, 30)), Hazard(330, 192, "pebble")),
    ),
    Level(
        name="Gauntlet",
        about="Everything at once. Good luck",
        stations=(
            Station(80, 290),
            Station(240, 120, "large", move=(40, 0, 5.0)),
            Station(400, 270, "large"),
            Station(560, 110, exit=True),
        ),
        crystals=((80, 200), (320, 195), (480, 190)),
        hazards=(
            Hazard(160, 205, "drone", move=(60, 0, 2.6)),
            Hazard(400, 200, "pebble", around=2, speed=1.6),
            Hazard(480, 110, "drone", move=(0, 60, 2.0)),
        ),
    ),
)
