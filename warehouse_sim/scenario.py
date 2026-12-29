"""Versioned planning inputs. Legacy packets remain strict and independent."""

from copy import deepcopy

from .calendar import FOREVER, center_calendar, windows
from .packet import RATE_FIELDS, validate_packet, validate_rates
from .validation import array, choice, integer, label, record, require

SCHEMA = "warehouse.v1"
DEFAULT_CENTER = "Line 1"


def from_packet(packet, *, cycle_s=None, opens_s=0):
    """A location per pick. Do not infer a shared SKU from equal distances."""
    finding = validate_packet(packet)
    if finding:
        raise ValueError(f"Duplicate order {finding['id']}")
    locations, orders = {}, []
    for order in packet["orders"]:
        lines = []
        for i, distance in enumerate(order["picks_m"], 1):
            sku = f"{order['id']}.{i}"
            locations[sku] = distance
            lines.append({"sku": sku, "qty": 1})
        orders.append({"id": order["id"], "due_s": order["due_s"], "lines": lines})
    data = {
        "schema": SCHEMA,
        "revision": "1",
        "name": "One aisle",
        "rates": {k: packet[k] for k in RATE_FIELDS},
        "orders": orders,
        "layouts": {"Current": {"locations": locations}},
    }
    if cycle_s is not None:
        data["centers"] = {DEFAULT_CENTER: {"cycle_s": cycle_s, "opens_s": opens_s}}
    return data


def _order(order, cart):
    record(
        order,
        "order",
        (
            "id",
            "due_s",
            "lines",
            "release_s",
            "priority",
            "center",
            "process_s",
            "setup_s",
            "requires",
            "correction_s",
            "cancel_s",
            "alternates",
            "revision",
            "repick",
        ),
    )
    key = label(order.get("id"), "order.id")
    integer(order.get("due_s"), f"{key}.due_s", None)
    for field in ("release_s", "priority", "setup_s", "correction_s", "cancel_s"):
        if field in order:
            integer(order[field], f"{key}.{field}")
    if "process_s" in order:
        integer(order["process_s"], f"{key}.process_s", 1)
    if "revision" in order:
        label(order["revision"], f"{key}.revision")
    for line in array(order.get("lines"), f"{key}.lines", nonempty=True):
        record(line, f"{key} line", ("sku", "qty", "weight_g", "volume_ml", "family"))
        label(line.get("sku"), f"{key}.sku")
        integer(line.get("qty"), f"{key}.qty", 1)
        for f in ("weight_g", "volume_ml"):
            if f in line or f in cart:
                integer(line.get(f), f"{key} per-unit {f}", 1)
        if "family" in line or cart.get("incompatible"):
            label(line.get("family"), f"{key}.family")
    if "repick" in order:
        repick = array(order["repick"], f"{key}.repick", nonempty=True)
        requested = {line["sku"] for line in order["lines"]}
        for sku in repick:
            require(label(sku, "repick SKU") in requested, f"{key}.repick requires a requested SKU")
        require(len(set(repick)) == len(repick), f"Repeated SKU in {key}.repick")
    return key


def versions(data, cutoff=FOREVER):
    """External calendars and conversions are frozen by the snapshot's owner."""
    if "supply" in data:
        ledger = record(data["supply"], "supply")
        cutoff = min(cutoff, integer(ledger.get("as_of_s", FOREVER), "supply.as_of_s"))
    output = {}
    for key, value in record(data.get("source_versions", {}), "source_versions").items():
        label(key, "source name")
        record(value, key, ("revision", "known_s"))
        output[key] = label(value.get("revision"), f"{key}.revision")
        known = integer(value.get("known_s"), f"{key}.known_s")
        require(known <= cutoff, f"{key} source version was not known at this cutoff")
    return output


def validate(data):
    record(
        data,
        "scenario",
        (
            "schema",
            "name",
            "revision",
            "rates",
            "orders",
            "layouts",
            "centers",
            "pickers",
            "sorters",
            "cart",
            "picker_windows",
            "sorter_windows",
            "delivery_s",
            "supply",
            "exclusive_aisles",
            "origin",
            "source_versions",
            "note",
        ),
    )
    require(data.get("schema") == SCHEMA, f"Expected schema {SCHEMA}")
    label(data.get("revision"), "scenario.revision")
    label(data.get("name"), "scenario.name")
    validate_rates(record(data.get("rates"), "rates", RATE_FIELDS))
    integer(data.get("pickers", 1), "pickers", 1, 32)
    integer(data.get("sorters", 0), "sorters", 0, 32)
    integer(data.get("delivery_s", 0), "delivery_s")
    for key in ("picker_windows", "sorter_windows"):
        if key in data:
            windows(data[key], key)
    require(type(data.get("exclusive_aisles", False)) is bool, "exclusive_aisles must be boolean")
    cart = record(
        data.get("cart", {}),
        "cart",
        ("weight_g", "volume_ml", "max_picks", "max_orders", "incompatible"),
    )
    for key in ("weight_g", "volume_ml", "max_picks", "max_orders"):
        if key in cart:
            integer(cart[key], f"cart.{key}", 1)
    for pair in array(cart.get("incompatible", []), "incompatible"):
        require(isinstance(pair, list) and len(pair) == 2, "Need pairs of incompatible families")
        for family in pair:
            label(family, "cart family")
    orders = array(data.get("orders"), "orders", nonempty=True)
    keys = set()
    for order in orders:
        key = _order(order, cart)
        require(key not in keys, f"Duplicate order {key}")
        keys.add(key)
    centers = record(data.get("centers", {}), "centers")
    for name, center in centers.items():
        label(name, "center")
        record(
            center,
            name,
            ("opens_s", "cycle_s", "windows", "sequence", "continuous", "interruptions"),
        )
        integer(center.get("cycle_s"), f"{name}.cycle_s", 1)
        integer(center.get("opens_s", 0), f"{name}.opens_s")
        center_calendar(center)
        choice(center.get("sequence", "fixed"), ("fixed", "ready", "priority"), "machine sequence")
        require(type(center.get("continuous", False)) is bool, "continuous must be boolean")
    for order in orders:
        for dep in array(order.get("requires", []), "requires"):
            label(dep, "required job")
            require(dep in keys and dep != order["id"], f"Unknown or self prerequisite {dep}")
        for name in [
            order.get("center", DEFAULT_CENTER),
            *array(order.get("alternates", []), "alternates"),
        ]:
            label(name, "station name")
            require(not centers or name in centers, f"Unknown center {name}")
    require(bool(record(data.get("layouts"), "layouts")), "Define at least one layout")
    for name in data["layouts"]:
        label(name, "layout name")
    for key in ("note", "origin"):
        if key in data:
            label(data[key], key)
    versions(data)
    return deepcopy(data)


def load_size(orders):
    lines = [line for order in orders for line in order["lines"]]
    return dict(
        max_orders=len(orders),
        max_picks=len(lines),
        **{
            key: sum(line.get(key, 0) * line["qty"] for line in lines)
            for key in ("weight_g", "volume_ml")
        },
    )


def fits(orders, cart):
    load = load_size(orders)
    families = {line.get("family") for order in orders for line in order["lines"]}
    return all(value <= cart.get(key, value) for key, value in load.items()) and not any(
        a in families and b in families for a, b in cart.get("incompatible", [])
    )
