from simulator.generator import Generator
from simulator.scenarios import SCENARIOS


def test_normal_scenario_produces_realistic_ranges() -> None:
    generator = Generator(SCENARIOS["NORMAL"])
    for _ in range(500):
        step = generator.step()
        sensor = step["sensor"]
        operations = step["operations"]

        assert 6.5 <= sensor["ph"] <= 8.5
        assert 200.0 <= sensor["tds"] <= 3000.0
        assert 150.0 <= sensor["orp"] <= 450.0
        assert sensor["conductivity"] > 0.1
        assert sensor["flow_rate"] > 0.0
        assert 0.0 <= sensor["blowdown_rate"] <= sensor["flow_rate"]
        assert 10.0 <= sensor["temperature"] <= 55.0

        assert 10.0 <= operations["server_load"] <= 100.0
        assert 20.0 <= operations["cooling_load"] <= 100.0
        assert operations["water_demand"] > 0.0
        assert operations["freshwater_intake"] >= 0.0
        assert 0.0 <= operations["stp_water_available"] <= 100.0


def test_water_balance_holds() -> None:
    generator = Generator(SCENARIOS["NORMAL"])
    for _ in range(200):
        operations = generator.step()["operations"]
        stp_share = operations["stp_water_available"] / 100.0
        stp_supply = operations["water_demand"] * stp_share
        freshwater = operations["freshwater_intake"]
        assert abs(stp_supply + freshwater - operations["water_demand"]) < 1.0


def test_high_load_raises_demand() -> None:
    normal = Generator(SCENARIOS["NORMAL"])
    high_load = Generator(SCENARIOS["HIGH_LOAD"])
    normal_demand = sum(normal.step()["operations"]["water_demand"] for _ in range(300)) / 300
    high_load_demand = sum(high_load.step()["operations"]["water_demand"] for _ in range(300)) / 300
    assert high_load_demand > normal_demand * 1.15


def test_unsafe_blowdown_concentrates_tds() -> None:
    generator = Generator(SCENARIOS["UNSAFE_BLOWDOWN"])
    readings = [generator.step()["sensor"]["tds"] for _ in range(100)]
    assert min(readings) > 1500.0


def test_low_stp_supply_raises_freshwater() -> None:
    normal = Generator(SCENARIOS["NORMAL"])
    stress = Generator(SCENARIOS["LOW_STP_SUPPLY"])
    normal_freshwater = sum(normal.step()["operations"]["freshwater_intake"] for _ in range(300)) / 300
    stress_freshwater = sum(stress.step()["operations"]["freshwater_intake"] for _ in range(300)) / 300
    assert stress_freshwater > normal_freshwater * 1.8


def test_cooling_load_tracks_ambient_temperature() -> None:
    cool_day = Generator(SCENARIOS["NORMAL"])
    hot_day = Generator(SCENARIOS["HIGH_TEMPERATURE"])
    cool_load = sum(cool_day.step()["operations"]["cooling_load"] for _ in range(300)) / 300
    hot_load = sum(hot_day.step()["operations"]["cooling_load"] for _ in range(300)) / 300
    assert hot_load > cool_load + 5.0