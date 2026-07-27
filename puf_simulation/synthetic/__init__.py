"""Phase D1 -- configurable synthetic SRAM startup model.

:class:`puf_simulation.synthetic.generator.SRAMGenerator` is the only place
in the framework that knows how to *fabricate* a simulated device's
intrinsic cell physics and produce power-up bit patterns from it. Every
downstream stage (enrollment, reconstruction, ...) only ever consumes
:class:`puf_simulation.core.models.SRAMImage` objects, so replacing this
module with a reader for real ESP32 cold-boot captures requires no changes
elsewhere -- see ``puf_simulation/README.md``.
"""

from __future__ import annotations
