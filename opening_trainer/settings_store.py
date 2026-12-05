from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path

from opening_trainer.atomic_io import atomic_write_text, finish_load, read_json_object


def _as_list(value) -> list:
    if not isinstance(value, list):
        raise TypeError("Liste erwartet")
    return value


@dataclass(frozen=True)
class AppSettings:
    last_pgn_folder: str = ""
    last_pgn_path: str = ""
    last_pgn_kind: str = ""
    train_color: str = "white"
    window_geometry: str = ""
    # Mehrere geladene PGN-Quellen (Dateien oder Ordner); beim Start werden alle
    # geladen und zusammengeführt. Leer = alte Einzelquelle (last_pgn_*) verwenden.
    pgn_sources: tuple = ()


class SettingsStore:
    """Speichert lokale Programmeinstellungen als JSON."""

    damaged = False   # beim Laden war etwas kaputt (siehe atomic_io.finish_load)

    def __init__(self, settings: AppSettings | None = None) -> None:
        self.settings = settings or AppSettings()

    def to_dict(self) -> dict:
        return asdict(self.settings)

    @classmethod
    def from_dict(cls, data: dict) -> "SettingsStore":
        return cls(
            AppSettings(
                last_pgn_folder=str(data.get("last_pgn_folder", "")),
                last_pgn_path=str(data.get("last_pgn_path", "")),
                last_pgn_kind=str(data.get("last_pgn_kind", "")),
                train_color=str(data.get("train_color", "white")),
                window_geometry=str(data.get("window_geometry", "")),
                pgn_sources=tuple(str(s) for s in _as_list(data.get("pgn_sources", []))),
            )
        )

    def update(
        self,
        *,
        last_pgn_folder: str | None = None,
        last_pgn_path: str | None = None,
        last_pgn_kind: str | None = None,
        train_color: str | None = None,
        window_geometry: str | None = None,
        pgn_sources: tuple | None = None,
    ) -> None:
        self.settings = AppSettings(
            last_pgn_folder=(
                self.settings.last_pgn_folder
                if last_pgn_folder is None
                else last_pgn_folder
            ),
            last_pgn_path=(
                self.settings.last_pgn_path
                if last_pgn_path is None
                else last_pgn_path
            ),
            last_pgn_kind=(
                self.settings.last_pgn_kind
                if last_pgn_kind is None
                else last_pgn_kind
            ),
            train_color=self.settings.train_color if train_color is None else train_color,
            window_geometry=(
                self.settings.window_geometry
                if window_geometry is None
                else window_geometry
            ),
            pgn_sources=self.settings.pgn_sources if pgn_sources is None else tuple(pgn_sources),
        )

    def save(self, path: str | Path) -> None:
        atomic_write_text(path, json.dumps(self.to_dict(), ensure_ascii=False, indent=2))

    @classmethod
    def load(cls, path: str | Path) -> "SettingsStore":
        """Lädt tolerant; ist die Datei unbrauchbar, bleibt eine »….defekt«-Kopie
        liegen und ``damaged`` ist gesetzt (Hinweis beim Start)."""
        data, damaged = read_json_object(path)
        try:
            store = cls.from_dict(data or {})
        except (KeyError, TypeError, ValueError, AttributeError):
            store, damaged = cls(), True
        return finish_load(store, path, damaged)
