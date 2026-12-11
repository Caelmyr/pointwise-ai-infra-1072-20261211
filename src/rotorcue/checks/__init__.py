"""Independent witness audio used to qualify score heads."""
from .device import smallest_tablet_image, tablet_preflight
from .envelope import joint_band, margins
from .qualification import disagreement, qualify, station_clearance

__all__ = ('disagreement', 'joint_band', 'margins', 'qualify', 'station_clearance', 'smallest_tablet_image', 'tablet_preflight')
