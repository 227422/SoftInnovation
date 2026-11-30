"""Two-level region dictionary (province → city).

Regions are display-only: they never enter notice filtering or recommendation.
The city id is what gets stored; the label is province short name + city short
name, e.g. 湖南长沙.
"""
from functools import lru_cache
from importlib.resources import files

from pydantic import BaseModel, ConfigDict


class CityOption(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    name: str
    short: str


class ProvinceOption(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    name: str
    short: str
    cities: tuple[CityOption, ...]


class RegionCatalog(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    items: tuple[ProvinceOption, ...]

    def label_of(self, region_id: str) -> str | None:
        """存储用的显示名：省份简称 + 城市简称，港澳台只显示省名。"""
        for province in self.items:
            for city in province.cities:
                if city.id == region_id:
                    if city.short in province.short:
                        return province.short
                    return f'{province.short}{city.short}'
        return None


@lru_cache(maxsize=1)
def load_region_catalog() -> RegionCatalog:
    data = files("campus_backend.catalog").joinpath("data/regions.json")
    return RegionCatalog.model_validate_json(data.read_bytes())


def list_regions(catalog: RegionCatalog) -> dict:
    return {
        "items": [
            {
                "id": province.id,
                "name": province.name,
                "short": province.short,
                "cities": [{"id": city.id, "name": city.name, "short": city.short}
                           for city in province.cities],
            }
            for province in catalog.items
        ],
        "message": "选填，只用于社区展示，不影响通知推送",
    }
