"""General settings, label presets and the address book."""

from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session, col, select

from ..core.database import engine
from ..core.models import Address, LabelPreset, Settings
from ..services.documents import Border
from ..vendors import VendorRegistry

router = APIRouter(tags=["Settings"])

Millimetres = Annotated[float, Field(gt=0, le=2000)]
Name = Annotated[str, Field(min_length=1, max_length=200)]
AddressLine = Annotated[str, Field(max_length=500)]


class SettingsUpdate(BaseModel):
    """Only the settings that are given change."""

    paper_width_mm: Millimetres = 58
    print_width_mm: Millimetres = 48
    default_dpi: Annotated[int, Field(ge=72, le=1200)] = 203
    speed: Annotated[int, Field(ge=0, le=255)] = 0
    energy: Annotated[int, Field(ge=0, le=65_535)] = 0
    feed_lines: Annotated[int, Field(ge=0, le=10_000)] = 50
    default_font: Name = "RobotoCondensed.ttf"
    intended_media_type: Literal["unknown", "continuous", "pre-cut", "both"] = "unknown"


class PresetCreate(BaseModel):
    name: Name
    description: Annotated[str, Field(max_length=2000)] | None = None
    media_type: Literal["continuous", "pre-cut", "any"] = "any"
    width_mm: Millimetres
    height_mm: Millimetres
    is_rotated: bool = False
    split_mode: bool = False
    border: Border = "none"


class AddressCreate(BaseModel):
    alias: Name
    name: AddressLine
    street: AddressLine
    zip: AddressLine
    city: AddressLine
    country: AddressLine


def _read_settings(session: Session) -> Settings:
    settings = session.get(Settings, 1) or Settings(default_font="")
    settings.default_font = settings.default_font or "RobotoCondensed.ttf"
    return settings


def _save(session: Session, record: Any) -> Any:
    session.add(record)
    session.commit()
    session.refresh(record)
    return record


@router.get("/api/settings")
def get_settings():
    with Session(engine) as session:
        return _save(session, _read_settings(session))


@router.post("/api/settings")
def update_settings(update: SettingsUpdate):
    with Session(engine) as session:
        settings = _read_settings(session)
        for name, value in update.model_dump(exclude_unset=True).items():
            setattr(settings, name, value)
        return _save(session, settings)


def _built_in_presets() -> set[str]:
    return {preset["name"] for preset in VendorRegistry.get_all_presets()}


@router.get("/api/presets")
def list_presets():
    """List the label sizes. Those that come with CatLabel cannot be deleted."""
    built_in = _built_in_presets()
    with Session(engine) as session:
        presets = session.exec(select(LabelPreset).order_by(col(LabelPreset.name)))
        return [
            {**preset.model_dump(), "built_in": preset.name in built_in}
            for preset in presets
        ]


@router.post("/api/presets")
def create_preset(preset: PresetCreate):
    with Session(engine) as session:
        taken = select(LabelPreset).where(LabelPreset.name == preset.name)
        if session.exec(taken).first():
            raise HTTPException(409, "There is already a preset with this name.")
        return _save(session, LabelPreset(**preset.model_dump()))


@router.delete("/api/presets/{preset_id}")
def delete_preset(preset_id: int):
    with Session(engine) as session:
        preset = session.get(LabelPreset, preset_id)
        if preset is None:
            raise HTTPException(404, "This preset is already gone.")
        if preset.name in _built_in_presets():
            raise HTTPException(409, "This preset comes with CatLabel, so it stays.")
        session.delete(preset)
        session.commit()
        return {"status": "ok"}


@router.get("/api/addresses")
def get_addresses():
    with Session(engine) as session:
        return session.exec(select(Address)).all()


@router.post("/api/addresses")
def create_address(address: AddressCreate):
    with Session(engine) as session:
        return _save(session, Address(**address.model_dump()))


@router.delete("/api/addresses/{address_id}")
def delete_address(address_id: int):
    with Session(engine) as session:
        address = session.get(Address, address_id)
        if address:
            session.delete(address)
            session.commit()
        return {"status": "deleted"}
