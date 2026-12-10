"""TSPLIB / CVRPLIB ``.vrp`` parser with strict validation.

The parser works purely in memory: it accepts the raw text (or bytes) of a file and
returns an :class:`Instance`. It never reads from or writes to disk on its own, so the
Streamlit app can parse uploads without persisting them.

Supported: single-depot CVRP, ``EDGE_WEIGHT_TYPE : EUC_2D``, sections
``NODE_COORD_SECTION``, ``DEMAND_SECTION``, ``DEPOT_SECTION`` (terminated by -1) and an
optional ``EOF``. Node IDs, coordinates, demands, depot and capacity are all read from the
input; nothing is hard-coded.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

MAX_FILE_BYTES = 5 * 1024 * 1024  # 5 MB is far beyond a ~400-customer instance
MAX_DIMENSION = 1500              # keeps the in-memory distance matrix bounded

_SECTIONS = {"NODE_COORD_SECTION", "DEMAND_SECTION", "DEPOT_SECTION"}
_UNSUPPORTED_SECTIONS = {
    "EDGE_WEIGHT_SECTION", "DISPLAY_DATA_SECTION", "TIME_WINDOW_SECTION",
    "PICKUP_SECTION", "SERVICE_TIME_SECTION", "EDGE_DATA_SECTION", "FIXED_EDGES_SECTION",
}
# Header keys that would imply constraints this classical CVRP model does not include.
_IGNORED_CONSTRAINT_KEYS = {"DISTANCE", "SERVICE_TIME", "VEHICLES", "TIME"}


class VRPParseError(ValueError):
    """Raised when an uploaded file is not a valid, compatible CVRP instance."""


@dataclass(frozen=True)
class Instance:
    name: str
    node_ids: List[int]                 # index 0 is the depot, then customers in file order
    coords: List[Tuple[float, float]]   # aligned with node_ids
    demands: List[int]                  # aligned with node_ids (depot demand = 0)
    capacity: int
    depot_id: int
    edge_weight_type: str = "EUC_2D"
    comment: str = ""
    warnings: List[str] = field(default_factory=list)

    @property
    def n_customers(self) -> int:
        return len(self.node_ids) - 1

    @property
    def total_demand(self) -> int:
        return sum(self.demands[1:])

    @property
    def min_vehicles_lb(self) -> int:
        """Trivial lower bound on vehicles: ceil(total demand / capacity)."""
        return math.ceil(self.total_demand / self.capacity) if self.capacity > 0 else 0


def _to_int(token: str, what: str, line_no: int) -> int:
    try:
        value = float(token)
    except ValueError:
        raise VRPParseError(f"Line {line_no}: {what} '{token}' is not a number.") from None
    if not math.isfinite(value) or value != int(value):
        raise VRPParseError(f"Line {line_no}: {what} '{token}' must be an integer.")
    return int(value)


def _to_float(token: str, what: str, line_no: int) -> float:
    try:
        value = float(token)
    except ValueError:
        raise VRPParseError(f"Line {line_no}: {what} '{token}' is not a number.") from None
    if not math.isfinite(value):
        raise VRPParseError(f"Line {line_no}: {what} '{token}' is not finite.")
    return value


def decode_upload(data: bytes) -> str:
    if len(data) == 0:
        raise VRPParseError("The uploaded file is empty.")
    if len(data) > MAX_FILE_BYTES:
        raise VRPParseError(
            f"The file is {len(data) / 1e6:.1f} MB; the limit is {MAX_FILE_BYTES / 1e6:.0f} MB.")
    if b"\x00" in data[:4096]:
        raise VRPParseError("The file looks binary, not a plain-text .vrp file.")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def parse_vrp(source, fallback_name: str = "uploaded instance") -> Instance:
    """Parse ``.vrp`` content (str or bytes) into a validated :class:`Instance`."""
    text = decode_upload(source) if isinstance(source, (bytes, bytearray)) else str(source)
    if not text.strip():
        raise VRPParseError("The file contains no data.")

    header: Dict[str, str] = {}
    coords: Dict[int, Tuple[float, float]] = {}
    demands: Dict[int, int] = {}
    depots: List[int] = []
    section: Optional[str] = None
    depot_terminated = False
    seen_sections = set()

    for line_no, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        tokens = line.split()
        head = tokens[0].rstrip(":").upper()

        if head == "EOF":
            break
        if head in _SECTIONS:
            if head in seen_sections:
                raise VRPParseError(f"Line {line_no}: section {head} appears twice.")
            seen_sections.add(head)
            section = head
            continue
        if head in _UNSUPPORTED_SECTIONS:
            raise VRPParseError(
                f"Line {line_no}: {head} is not supported. This tool solves the classical "
                "CVRP with EUC_2D coordinates only.")
        if ":" in line and not _looks_numeric(tokens[0]):
            key, _, value = line.partition(":")
            header[key.strip().upper()] = value.strip()
            section = None
            continue

        if section is None:
            raise VRPParseError(f"Line {line_no}: unexpected content '{line[:60]}'.")
        if section == "NODE_COORD_SECTION":
            if len(tokens) < 3:
                raise VRPParseError(f"Line {line_no}: expected 'id x y' in NODE_COORD_SECTION.")
            nid = _to_int(tokens[0], "node id", line_no)
            if nid in coords:
                raise VRPParseError(f"Line {line_no}: node id {nid} has duplicate coordinates.")
            coords[nid] = (_to_float(tokens[1], "x coordinate", line_no),
                           _to_float(tokens[2], "y coordinate", line_no))
        elif section == "DEMAND_SECTION":
            if len(tokens) < 2:
                raise VRPParseError(f"Line {line_no}: expected 'id demand' in DEMAND_SECTION.")
            nid = _to_int(tokens[0], "node id", line_no)
            if nid in demands:
                raise VRPParseError(f"Line {line_no}: node id {nid} has duplicate demand.")
            dem = _to_int(tokens[1], "demand", line_no)
            if dem < 0:
                raise VRPParseError(f"Line {line_no}: demand of node {nid} is negative.")
            demands[nid] = dem
        elif section == "DEPOT_SECTION":
            for tok in tokens:
                val = _to_int(tok, "depot id", line_no)
                if val == -1:
                    depot_terminated = True
                    section = None
                    break
                depots.append(val)

    warnings: List[str] = []
    # ---- header checks -------------------------------------------------------------
    ptype = header.get("TYPE", "CVRP").split()[0].upper() if header.get("TYPE") else "CVRP"
    if ptype != "CVRP":
        raise VRPParseError(f"TYPE is '{ptype}'; only CVRP files are supported.")
    ewt = header.get("EDGE_WEIGHT_TYPE", "").upper()
    if not ewt:
        raise VRPParseError("EDGE_WEIGHT_TYPE is missing (EUC_2D is required).")
    if ewt != "EUC_2D":
        raise VRPParseError(f"EDGE_WEIGHT_TYPE is '{ewt}'; only EUC_2D is supported.")
    if "DIMENSION" not in header:
        raise VRPParseError("DIMENSION is missing from the header.")
    dimension = _to_int(header["DIMENSION"], "DIMENSION", 0)
    if dimension < 2:
        raise VRPParseError("DIMENSION must be at least 2 (one depot and one customer).")
    if dimension > MAX_DIMENSION:
        raise VRPParseError(f"DIMENSION {dimension} exceeds the supported maximum of {MAX_DIMENSION}.")
    if "CAPACITY" not in header:
        raise VRPParseError("CAPACITY is missing from the header.")
    capacity = _to_int(header["CAPACITY"], "CAPACITY", 0)
    if capacity <= 0:
        raise VRPParseError("CAPACITY must be a positive integer.")
    for key in _IGNORED_CONSTRAINT_KEYS & header.keys():
        warnings.append(f"Header field {key} is ignored: this tool models the classical CVRP "
                        "(capacity only, no route-length or time limits).")

    # ---- section checks -----------------------------------------------------------
    for sec in ("NODE_COORD_SECTION", "DEMAND_SECTION", "DEPOT_SECTION"):
        if sec not in seen_sections:
            raise VRPParseError(f"{sec} is missing.")
    if not depot_terminated:
        raise VRPParseError("DEPOT_SECTION must be terminated by -1.")
    if len(coords) != dimension:
        raise VRPParseError(f"DIMENSION is {dimension} but NODE_COORD_SECTION has {len(coords)} nodes.")
    if len(demands) != dimension:
        raise VRPParseError(f"DIMENSION is {dimension} but DEMAND_SECTION has {len(demands)} nodes.")
    if set(coords) != set(demands):
        only_c = sorted(set(coords) - set(demands))[:5]
        only_d = sorted(set(demands) - set(coords))[:5]
        raise VRPParseError(
            f"Node IDs differ between sections (coordinates only: {only_c}, demand only: {only_d}).")
    if len(depots) == 0:
        raise VRPParseError("DEPOT_SECTION lists no depot.")
    if len(depots) > 1:
        raise VRPParseError(f"{len(depots)} depots listed; only single-depot CVRP is supported.")
    depot_id = depots[0]
    if depot_id not in coords:
        raise VRPParseError(f"Depot id {depot_id} has no coordinates.")
    if demands[depot_id] != 0:
        raise VRPParseError(f"The depot (node {depot_id}) has non-zero demand {demands[depot_id]}.")

    customer_ids = [nid for nid in coords if nid != depot_id]  # file order
    too_big = [nid for nid in customer_ids if demands[nid] > capacity]
    if too_big:
        raise VRPParseError(
            f"{len(too_big)} customer(s) have demand above vehicle capacity {capacity} "
            f"(e.g. node {too_big[0]}: {demands[too_big[0]]}); no feasible plan exists without split deliveries.")
    zero = [nid for nid in customer_ids if demands[nid] == 0]
    if zero:
        warnings.append(f"{len(zero)} customer(s) have zero demand; they are still visited exactly once.")

    node_ids = [depot_id] + customer_ids
    return Instance(
        name=header.get("NAME", "").strip() or fallback_name,
        node_ids=node_ids,
        coords=[coords[i] for i in node_ids],
        demands=[0] + [demands[i] for i in customer_ids],
        capacity=capacity,
        depot_id=depot_id,
        edge_weight_type=ewt,
        comment=header.get("COMMENT", ""),
        warnings=warnings,
    )


def _looks_numeric(tok: str) -> bool:
    try:
        float(tok)
        return True
    except ValueError:
        return False

