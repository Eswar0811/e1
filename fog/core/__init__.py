"""Pipeline orchestration: wires source -> parser -> auth -> replay -> db -> ack -> log."""

from fog.core.bootstrap import FogStack, build_stack
from fog.core.processor import PacketProcessor, ProcessingOutcome

__all__ = ["FogStack", "PacketProcessor", "ProcessingOutcome", "build_stack"]
