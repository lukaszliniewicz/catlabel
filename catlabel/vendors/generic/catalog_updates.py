"""Apply the explicitly selected upstream updates to the immutable base catalog."""

from __future__ import annotations

import copy
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, cast

from .catalog_snapshot import validate_snapshot

BASE_COMMIT = "f676917257b5d1f869e0f13beff03785258e2a2e"
LUCK_UPDATE_COMMIT = "76b3171bb956603277f7d97863d7e607d3de2e89"
LUCK_UPDATE_FILENAME = "luck_a4_updates.json"
# The base catalog prints these two at twice their normal heat.
HEAT_UPDATE: dict[str, dict[str, dict[str, int]]] = {
    profile_key: {
        "image": {"low": 10000, "middle": 10000, "high": 15000},
        "text": {"low": 15000, "middle": 15000, "high": 20000},
    }
    for profile_key in ("mx02", "mx03")
}
P11_PAPERS = {
    "toprint_p11_tag": ("Label", "tag"),
    "toprint_p11_black_mark": ("Black mark", "black_tag"),
}
HP6_C_PAPERS = {
    "xeasylabel_hp6_c_plain": ("Continuous", "plain"),
    "xeasylabel_hp6_c_tag": ("Label", "tag"),
}
ALLOWED_MODEL_KEYS = frozenset({"luck_apa41", "luck_apa49"})
BASE_PROFILE_KEYS = frozenset(
    {
        "luck_a40",
        "luck_a41_luckp",
        "luck_a42_luckp",
        "luck_a49h",
        "luck_a4_compressed_tattoo",
        "luck_a4_compressed_tattoo_96",
        "luck_a4_compressed_tattoo_96_dense",
        "luck_a80h_way1",
        "luck_apl86",
        "luck_apl86h",
        "luck_d80",
        "luck_d80h",
        "luck_lujiang_a4",
        "luck_lujiang_a4_dense",
        "luck_u8",
    }
)
ALLOWED_PROFILE_KEYS = BASE_PROFILE_KEYS | {"luck_apa41"}
ALLOWED_PRESET_KEYS = frozenset(
    {
        "blacktag_1616r",
        "blacktag_1648r",
        "blacktag_2496r",
        "tag_1616r",
        "tag_1648r",
        "tag_2496r",
        "tattoo_1616r",
        "tattoo_1648r",
        "tattoo_2496r",
        "luck_a4_folder_a4",
        "luck_a4_folder_a5",
        "luck_a4_folder_letter",
        "luck_a4_folder_legal",
        "luck_a4_folder_a4_300dpi",
        "luck_a4_folder_a5_300dpi",
        "luck_a4_folder_letter_300dpi",
        "luck_a4_folder_legal_300dpi",
        "luck_a4_roll_56mm",
        "luck_a4_roll_77mm",
        "luck_a4_roll_107mm",
        "luck_a4_roll_148mm",
        "luck_a4_roll_210mm",
        "luck_a4_roll_216mm",
        "luck_a4_roll_56mm_300dpi",
        "luck_a4_roll_77mm_300dpi",
        "luck_a4_roll_107mm_300dpi",
        "luck_a4_roll_148mm_300dpi",
        "luck_a4_roll_210mm_300dpi",
        "luck_a4_roll_216mm_300dpi",
    }
)
_UPDATE_KEYS = {
    "schema_version",
    "base_commit",
    "commit",
    "models",
    "profiles",
    "paper_presets",
}


def _object(value: object, field: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(
            f"Invalid Luck A4 updates {field}: expected an object with string keys"
        )
    entries = cast(dict[object, object], value)
    if any(not isinstance(key, str) for key in entries):
        raise ValueError(f"Invalid Luck A4 updates {field}: expected string keys")
    return cast(dict[str, Any], value)


def _records(value: object, field: str, key: str) -> dict[str, dict[str, Any]]:
    if not isinstance(value, list):
        raise ValueError(f"Invalid Luck A4 updates {field}: expected a list")
    records: dict[str, dict[str, Any]] = {}
    for raw in cast(list[object], value):
        record = _object(raw, field)
        identifier = record.get(key)
        if not isinstance(identifier, str) or not identifier:
            raise ValueError(f"Invalid Luck A4 updates {field}: missing {key}")
        if identifier in records:
            raise ValueError(
                f"Invalid Luck A4 updates {field}: duplicate {identifier!r}"
            )
        records[identifier] = record
    return records


def _preset_keys(profile: dict[str, Any]) -> set[str]:
    raw = profile.get("paper_presets")
    if not isinstance(raw, list) or not raw:
        raise ValueError(
            "Invalid Luck A4 updates profile paper_presets: expected nonempty string list"
        )
    keys: set[str] = set()
    for key in cast(list[object], raw):
        if not isinstance(key, str) or not key:
            raise ValueError(
                "Invalid Luck A4 updates profile paper_presets: expected nonempty strings"
            )
        keys.add(key)
    return keys


def _validate_pipeline(raw: object, field: str) -> None:
    pipeline = _object(raw, field)
    if pipeline.get("formats") != ["bw1"]:
        raise ValueError(
            f"Invalid Luck A4 updates {field}: only bw1 format is approved"
        )
    encoding = pipeline.get("encoding")
    if not isinstance(encoding, str) or encoding not in {
        "luck_normal_raw",
        "luck_normal_compressed",
    }:
        raise ValueError(
            f"Invalid Luck A4 updates {field}: unapproved Luck A4 encoding"
        )


def apply_luck_updates(bundle: object, updates: object) -> dict[str, Any]:
    """Validate and merge the fixed Luck A4 scope without mutating either input."""
    base = validate_snapshot(bundle)
    if base["source"]["commit"] != BASE_COMMIT:
        raise ValueError("Luck A4 updates require the pinned v0.8.1 base commit")
    overlay = _object(updates, "root")
    if set(overlay) != _UPDATE_KEYS:
        raise ValueError(
            "Invalid Luck A4 updates: unexpected or missing top-level keys"
        )
    if type(overlay["schema_version"]) is not int or overlay["schema_version"] != 1:
        raise ValueError("Invalid Luck A4 updates: expected schema_version 1")
    if overlay["base_commit"] != BASE_COMMIT or overlay["commit"] != LUCK_UPDATE_COMMIT:
        raise ValueError(
            "Invalid Luck A4 updates: commits do not match the selected pins"
        )

    models = _records(overlay["models"], "models", "model_key")
    profiles = _records(overlay["profiles"], "profiles", "profile_key")
    presets = _object(overlay["paper_presets"], "paper_presets")
    if frozenset(models) != ALLOWED_MODEL_KEYS:
        raise ValueError(
            "Invalid Luck A4 updates: expected only luck_apa41 and luck_apa49"
        )
    if frozenset(profiles) != ALLOWED_PROFILE_KEYS:
        raise ValueError(
            "Invalid Luck A4 updates: expected the 16 selected Luck A4 profiles"
        )

    base_catalogs = _object(base["catalogs"], "base catalogs")
    base_profiles = _records(
        base_catalogs["catalog_profiles.json"], "base profiles", "profile_key"
    )
    base_models = _records(
        base_catalogs["catalog_models.json"], "base models", "model_key"
    )
    if "luck_apa41" not in base_models or not set(base_profiles) >= BASE_PROFILE_KEYS:
        raise ValueError(
            "Luck A4 updates base is missing the selected original records"
        )
    for key in BASE_PROFILE_KEYS:
        if (
            _object(base_profiles[key].get("protocol_default"), "base protocol").get(
                "type"
            )
            != "luck_normal_a4"
        ):
            raise ValueError(
                f"Luck A4 updates base profile {key!r} is outside the approved protocol"
            )

    referenced_presets: set[str] = set()
    for key, profile in profiles.items():
        protocol = _object(profile.get("protocol_default"), f"{key}.protocol_default")
        expected_protocol = (
            base_profiles[key]["protocol_default"]
            if key in BASE_PROFILE_KEYS
            else {"type": "luck_normal_a4", "packets_type": "lujiang_a4"}
        )
        if protocol != expected_protocol:
            raise ValueError(f"Invalid Luck A4 updates {key}: unapproved protocol")
        _validate_pipeline(
            profile.get("default_image_pipeline"), f"{key}.default_image_pipeline"
        )
        referenced_presets.update(_preset_keys(profile))
    if set(presets) != referenced_presets or frozenset(presets) != ALLOWED_PRESET_KEYS:
        raise ValueError(
            "Invalid Luck A4 updates: presets must match selected profile references exactly"
        )
    base_presets = _object(
        base_catalogs["catalog_paper_presets.json"], "base paper presets"
    )
    if any(
        key in base_presets and base_presets[key] != preset
        for key, preset in presets.items()
    ):
        raise ValueError(
            "Invalid Luck A4 updates: original paper presets must stay unchanged"
        )
    for key, model in models.items():
        profile_key = model.get("profile_key")
        if not isinstance(profile_key, str) or profile_key not in ALLOWED_PROFILE_KEYS:
            raise ValueError(
                f"Invalid Luck A4 updates {key}: unapproved profile reference"
            )
        if "protocol_override" in model:
            protocol = _object(model["protocol_override"], f"{key}.protocol_override")
            # Neither selected source model overrides its profile recipe.
            if protocol:
                raise ValueError(
                    f"Invalid Luck A4 updates {key}: unapproved protocol override"
                )
        if "image_pipeline_override" in model:
            _validate_pipeline(
                model["image_pipeline_override"], f"{key}.image_pipeline_override"
            )

    merged = copy.deepcopy(base)
    catalogs = _object(merged["catalogs"], "catalogs")
    catalogs["catalog_models.json"] = [
        models.pop(key, item) for key, item in base_models.items()
    ]
    catalogs["catalog_models.json"].extend(models.values())
    catalogs["catalog_profiles.json"] = [
        profiles.pop(key, item) for key, item in base_profiles.items()
    ]
    catalogs["catalog_profiles.json"].extend(profiles.values())
    catalogs["catalog_paper_presets.json"].update(copy.deepcopy(presets))
    # Deep-copy replacements too: returned mutable JSON must never alias the overlay.
    return validate_snapshot(copy.deepcopy(merged))


def _update_heat(catalogs: dict[str, Any]) -> None:
    for profile in catalogs["catalog_profiles.json"]:
        heat = HEAT_UPDATE.get(profile["profile_key"])
        if heat is not None:
            profile["print_defaults"]["energy"] = copy.deepcopy(heat)


def _split_p11(catalogs: dict[str, Any]) -> None:
    """Give the 12 mm ToPrint P11 its own model beside the 48 mm ones."""
    models = catalogs["catalog_models.json"]
    profiles = catalogs["catalog_profiles.json"]
    wide = next(m for m in models if m["model_key"] == "toprint_hprt_esc_zl1")
    wide["detections"][0]["prefixes"].remove("P11")
    recipe = next(p for p in profiles if p["profile_key"] == wide["profile_key"])
    key = "toprint_hprt_esc_p11"
    models.append(
        {
            **copy.deepcopy(wide),
            "model_key": key,
            "profile_key": key,
            "detections": [{"prefixes": ["P11"]}],
        }
    )
    profiles.append(
        {
            **copy.deepcopy(recipe),
            "profile_key": key,
            "paper_presets": list(P11_PAPERS),
        }
    )
    for paper, (label, paper_mode) in P11_PAPERS.items():
        catalogs["catalog_paper_presets.json"][paper] = {
            "label": label,
            "paper_mode": paper_mode,
            "paper_width_px": 88,
            "render_width_px": 88,
        }


def _detect_v5x_by_advertisement(catalogs: dict[str, Any]) -> None:
    """Tell V5X printers by what they advertise, not by their Bluetooth address.

    Each of these names stands for two printers with different protocols. The base
    catalog takes those with an address that ends in 59 for the V5X ones.
    """
    models = catalogs["catalog_models.json"]
    by_address = [m for m in models if m["model_key"].endswith("_mac59")]
    names = [
        name
        for model in by_address
        for detection in model["detections"]
        for name in detection["exact_names"]
    ]
    v5x = next(m for m in models if m["model_key"] == "v5x")
    v5x["detections"].append(
        {
            "exact_names": names,
            "manufacturer_data_suffixes": ["59"],
            "manufacturer_data_lengths": [5, 7],
        }
    )
    catalogs["catalog_models.json"] = [m for m in models if m not in by_address]


def _add_black_printer(catalogs: dict[str, Any]) -> None:
    ctp500 = next(
        m
        for m in catalogs["catalog_models.json"]
        if m["model_key"] == "instaprint_ctp500_coreprint"
    )
    ctp500["detections"][0]["prefixes"].append("Black Printer")


def _add_hp6_c(catalogs: dict[str, Any]) -> None:
    """Add the XEasyLabel HP6-C, which shares its protocol with the Orgstra S001."""
    s001 = next(
        p
        for p in catalogs["catalog_profiles.json"]
        if p["profile_key"] == "yk_astra_p1_s001"
    )
    key = "xeasylabel_hp6_c"
    catalogs["catalog_origin_apps.json"]["com.labelprinter.app"] = "XEasyLabel"
    catalogs["catalog_models.json"].append(
        {
            "model_key": key,
            "marketing_names": ["XEasyLabel HP6-C"],
            "profile_key": key,
            "detections": [{"exact_names": ["HP6-C"]}],
            "whitespace_mode": "preserve",
            "origin_ids": ["com.labelprinter.app"],
        }
    )
    catalogs["catalog_profiles.json"].append(
        {
            **copy.deepcopy(s001),
            "profile_key": key,
            "one_length": 8,
            "has_id": False,
            "back_paper_num": 0,
            "post_print_feed_count": 0,
            "protocol_default": {"type": "yk_astra_p1", "packets_type": key},
            "stream": {"chunk_size": 298, "delay_ms": 20},
            "paper_presets": list(HP6_C_PAPERS),
        }
    )
    for paper, (label, paper_mode) in HP6_C_PAPERS.items():
        catalogs["catalog_paper_presets.json"][paper] = {
            "label": label,
            "paper_mode": paper_mode,
            "paper_width_px": 93,
            "render_width_px": 88,
            "left_padding_px": 5,
        }


@dataclass(frozen=True)
class CatalogUpdate:
    """A later upstream correction, applied in place to a copy of the base catalog."""

    commit: str
    scope: str
    apply: Callable[[dict[str, Any]], None]


CATALOG_UPDATES = (
    CatalogUpdate(
        "fea985b20dbfe06067be122b4b28c5e39b8fb48a", "MX02 and MX03 heat", _update_heat
    ),
    CatalogUpdate(
        "8ad78ebb6394235bd39ffef23dabe83885158f6d", "ToPrint P11", _split_p11
    ),
    CatalogUpdate(
        "96f7ea63268aba4b256ea7dc8406c6b78bc9b28e",
        "V5X by advertisement",
        _detect_v5x_by_advertisement,
    ),
    CatalogUpdate(
        "441561db0dd69128483f7405e302f059312f8c62",
        "CTP500 name Black Printer",
        _add_black_printer,
    ),
    CatalogUpdate(
        "a80aeb0c56ee76a251a47945edb0eaffbdd4eac7", "XEasyLabel HP6-C", _add_hp6_c
    ),
)
