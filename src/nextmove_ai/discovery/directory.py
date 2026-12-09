"""Load the bundled or user-supplied directory of public ATS boards."""

import tomllib
from importlib.resources import files
from pathlib import Path
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .models import Board, Provider


class BoardDirectory(BaseModel):
    model_config = ConfigDict(extra="forbid")

    boards: tuple[Board, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_boards(self) -> Self:
        keys = set()
        identities = set()
        for board in self.boards:
            identity = (board.provider, board.lever_eu, board.slug)
            if board.key.casefold() in keys or identity in identities:
                raise ValueError(f"Duplicate directory key or board: {board.key}")
            if board.lever_eu and board.provider != Provider.LEVER:
                raise ValueError(f"lever_eu is only valid for Lever: {board.key}")
            if (
                board.greenhouse_pay_transparency
                and board.provider != Provider.GREENHOUSE
            ):
                raise ValueError(
                    f"Pay transparency opt-in requires Greenhouse: {board.key}"
                )
            keys.add(board.key.casefold())
            identities.add(identity)
        return self


def load_directory(path: Path | None = None) -> BoardDirectory:
    resource = path if path is not None else files(__package__).joinpath("boards.toml")
    return BoardDirectory.model_validate(
        tomllib.loads(resource.read_text(encoding="utf-8"))
    )


def select_boards(
    boards: tuple[Board, ...],
    company_keys: list[str] | None,
    providers: list[str] | None,
) -> tuple[Board, ...]:
    known_keys = {board.key.casefold() for board in boards}
    selected_keys = {key.casefold() for key in company_keys or []}
    if unknown := selected_keys - known_keys:
        raise ValueError(f"Unknown company board key(s): {', '.join(sorted(unknown))}")
    selected = tuple(
        board
        for board in boards
        if (not selected_keys or board.key.casefold() in selected_keys)
        and (not providers or board.provider in providers)
    )
    if not selected:
        raise ValueError(
            "No configured boards match the selected companies and sources"
        )
    return selected
