from dataclasses import dataclass


@dataclass(frozen=True)
class Scenario:
    key: str
    label: str
    description: str
    severity: str = "green"
    temperature_offset: float = 0.0
    server_load: float = 0.72
    humidity_offset: float = 0.0
    tds_target: float | None = None
    stp_share: float = 0.7
    water_multiplier: float = 1.0
    blowdown_multiplier: float = 1.0


SCENARIOS: dict[str, Scenario] = {
    "NORMAL": Scenario(
        key="NORMAL",
        label="Normal Operation",
        description="Typical mid-capacity operations with steady reclaimed-water supply.",
    ),
    "HIGH_TEMPERATURE": Scenario(
        key="HIGH_TEMPERATURE",
        label="Extreme Temperature",
        description="Heatwave raises ambient temperature and evaporative cooling demand.",
        severity="yellow",
        temperature_offset=7.0,
        tds_target=980.0,
        water_multiplier=1.12,
    ),
    "HIGH_LOAD": Scenario(
        key="HIGH_LOAD",
        label="High Data Center Load",
        description="Surge in IT load raises cooling and water demand sharply.",
        severity="yellow",
        server_load=0.95,
        temperature_offset=1.5,
        water_multiplier=1.15,
    ),
    "HIGH_TDS": Scenario(
        key="HIGH_TDS",
        label="High TDS Concentration",
        description="Dissolved solids accumulate toward scaling risk.",
        severity="yellow",
        tds_target=1550.0,
    ),
    "LOW_STP_SUPPLY": Scenario(
        key="LOW_STP_SUPPLY",
        label="Low STP Availability",
        description="Reclaimed-water supply drops; freshwater must cover the gap.",
        severity="yellow",
        stp_share=0.3,
    ),
    "WATER_STRESS": Scenario(
        key="WATER_STRESS",
        label="Water Stress",
        description="Hot, heavily loaded, and supply-constrained conditions.",
        severity="red",
        temperature_offset=3.5,
        server_load=0.88,
        tds_target=1200.0,
        stp_share=0.25,
        water_multiplier=1.1,
    ),
    "UNSAFE_BLOWDOWN": Scenario(
        key="UNSAFE_BLOWDOWN",
        label="Unsafe Blowdown",
        description="Blowdown water quality crosses the prototype safety threshold.",
        severity="red",
        tds_target=2100.0,
    ),
    "RECOVERY": Scenario(
        key="RECOVERY",
        label="Recovery",
        description="Conditions return to normal and reclaimed supply is restored.",
        tds_target=850.0,
        stp_share=0.85,
    ),
}