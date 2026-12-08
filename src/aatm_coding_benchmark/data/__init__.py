"""Dataset loaders. Each returns a list of `Document`."""

from aatm_coding_benchmark.data.aci import load_aci
from aatm_coding_benchmark.data.mdace import load_mdace
from aatm_coding_benchmark.data.models import Document, EvidenceSpan

__all__ = ["Document", "EvidenceSpan", "load_aci", "load_mdace"]
