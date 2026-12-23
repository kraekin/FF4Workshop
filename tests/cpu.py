"""The simulator, under the name that the tests use."""

from ff4workshop.simulator.cpu import Cpu, Stopped
from ff4workshop.simulator.instructions import I, M

__all__ = ["Cpu", "I", "M", "Stopped"]
