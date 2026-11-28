import logging
from threading import Lock

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field, ValidationError

from opentickertx.presets import PRESETS
from opentickertx.routes.deps import Con
from opentickertx.screener import ScreenDefinition

presets_router = APIRouter(prefix="/api/presets")
screens_router = APIRouter(prefix="/api/screens")
write_lock = Lock()
logger = logging.getLogger(__name__)


class PresetResponse(BaseModel):
    name: str
    description: str
    definition: ScreenDefinition


class SavedScreenCreate(BaseModel):
    name: str = Field(max_length=100)
    definition: ScreenDefinition


class SavedScreenUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=100)
    definition: ScreenDefinition | None = None


class SavedScreenResponse(BaseModel):
    id: int
    name: str
    definition: ScreenDefinition


@presets_router.get("")
def list_presets() -> list[PresetResponse]:
    return [
        PresetResponse(
            name=p.name,
            description=p.description,
            definition=p.definition,
        )
        for p in PRESETS
    ]


@screens_router.get("")
def list_screens(con: Con) -> list[SavedScreenResponse]:
    rows = con.execute(
        "SELECT id, name, definition FROM saved_screens ORDER BY updated_at DESC, id DESC"
    ).fetchall()
    result = []
    for id_, name, def_json in rows:
        try:
            parsed_def = ScreenDefinition.model_validate_json(def_json)
        except ValidationError:
            logger.warning("Skipping invalid saved screen %s", id_)
            continue
        result.append(SavedScreenResponse(id=id_, name=name, definition=parsed_def))
    return result


@screens_router.post("", status_code=201)
def create_screen(con: Con, payload: SavedScreenCreate) -> SavedScreenResponse:
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Screen name cannot be empty")

    def_json = payload.definition.model_dump_json()

    with write_lock:
        existing = con.execute(
            "SELECT 1 FROM saved_screens WHERE lower(name) = lower(?)", [name]
        ).fetchone()
        if existing is not None:
            raise HTTPException(status_code=409, detail=f"A screen named '{name}' already exists")

        row = con.execute(
            """
            INSERT INTO saved_screens (name, definition, updated_at)
            VALUES (?, ?, current_timestamp)
            RETURNING id, name, definition
            """,
            [name, def_json],
        ).fetchone()

    return SavedScreenResponse(
        id=row[0],
        name=row[1],
        definition=ScreenDefinition.model_validate_json(row[2]),
    )


@screens_router.put("/{screen_id}")
def update_screen(con: Con, screen_id: int, payload: SavedScreenUpdate) -> SavedScreenResponse:
    if payload.name is None and payload.definition is None:
        raise HTTPException(status_code=422, detail="No fields provided to update")

    with write_lock:
        row = con.execute(
            "SELECT id, name, definition FROM saved_screens WHERE id = ?", [screen_id]
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Screen not found")

        new_name = row[1]
        if payload.name is not None:
            trimmed = payload.name.strip()
            if not trimmed:
                raise HTTPException(status_code=422, detail="Screen name cannot be empty")
            duplicate = con.execute(
                "SELECT 1 FROM saved_screens WHERE lower(name) = lower(?) AND id != ?",
                [trimmed, screen_id],
            ).fetchone()
            if duplicate is not None:
                raise HTTPException(
                    status_code=409, detail=f"A screen named '{trimmed}' already exists"
                )
            new_name = trimmed

        new_def_json = (
            payload.definition.model_dump_json() if payload.definition is not None else row[2]
        )

        updated_row = con.execute(
            """
            UPDATE saved_screens
            SET name = ?, definition = ?, updated_at = current_timestamp
            WHERE id = ?
            RETURNING id, name, definition
            """,
            [new_name, new_def_json, screen_id],
        ).fetchone()

    return SavedScreenResponse(
        id=updated_row[0],
        name=updated_row[1],
        definition=ScreenDefinition.model_validate_json(updated_row[2]),
    )


@screens_router.delete("/{screen_id}", status_code=204)
def delete_screen(con: Con, screen_id: int) -> Response:
    with write_lock:
        deleted = con.execute(
            "DELETE FROM saved_screens WHERE id = ? RETURNING id", [screen_id]
        ).fetchone()
        if deleted is None:
            raise HTTPException(status_code=404, detail="Screen not found")
    return Response(status_code=204)
