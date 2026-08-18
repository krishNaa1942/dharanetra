export const GLOSSARY: Record<string, string> = {
  "L/min":
    "Litres per minute — how fast water is flowing. Think of a garden hose: a kitchen tap is about 8–12 L/min; the cooling tower here needs hundreds.",
  kL: "Kilolitres = 1,000 litres. About the size of a small car.",
  ppm: "Parts per million — a tiny measure of dissolved minerals in the water. Tap water is often 100–300 ppm; seawater is ~35,000.",
  TDS:
    "Total dissolved solids — minerals and salts dissolved in the water. High TDS means more scale on pipes and heat exchangers, so the system monitors it like a doctor monitors blood pressure.",
  ORP:
    "Oxidation-reduction potential — how aggressive the water is at cleaning or corroding. Higher is generally healthier for the loop.",
  pH: "How acidic or basic the water is (0–14, 7 is neutral).",
  Conductivity: "How well the water carries electricity — rises with dissolved salts.",
  "Water demand": "How much water the cooling tower needs right now.",
  "Water quality score":
    "A single 0–100 grade the system computes from pH, dissolved minerals (TDS), cleanliness (ORP) and temperature. 85+ is safe to reuse; below that, treatment is recommended.",
  "Cooling load": "How hard the cooling tower is working, as a % of its full capacity.",
  "STP reclaimed supply":
    "Share of the tower's water that comes from treated wastewater instead of fresh water. 100% means zero fresh water used.",
  "Blowdown":
    "A small deliberate drain from the cooling loop that flushes out concentrated minerals. It keeps the water quality safe but uses water.",
  "Freshwater reduction":
    "How much fresh water the plant saves by reusing treated wastewater, compared with a plant that uses only fresh water.",
  "Reuse rate": "Share of the plant's water needs that come from recycled water.",
  WUE: "Water usage effectiveness — litres of water used per kWh of IT compute. Lower is better.",
  "Forecast (30 min)": "What the AI model predicts water demand will be in the next half hour.",
  "Prediction interval":
    "The 80% band around a forecast: if the world behaved like the training data, the real value would land inside it 8 out of 10 times.",
  "Persistence baseline":
    "The simplest possible forecast — 'tomorrow equals today'. A real model must beat it before it is allowed to serve.",
  "Decision": "The system's recommendation for what to do with the water: reuse it, treat it, or block it.",
  Confidence: "How sure the system is about its recommendation, from 0–100%.",
  "Cycles of concentration":
    "How many times water is reused in the loop before leaving as blowdown. More cycles = less water used, but a higher salt concentration.",
  "TDS equilibrium":
    "The TDS level the loop will settle at if nothing changes. If measured TDS is well above it, scaling risk is building.",
  "TDS τ": "How fast (in minutes) the water's mineral level moves toward equilibrium.",
  "ZLD": "Zero Liquid Discharge — treating waste water until nothing is discharged; the solids are captured and removed.",
  "Makeup": "Fresh water added to the loop to replace what evaporated or was drained.",
  Evaporation: "Water that leaves the tower as vapour — the loop's main water loss.",
  Drift: "Tiny water droplets carried away by the tower's airflow.",
  "Reclaimed water": "Wastewater treated by the STP and reused instead of fresh water.",
  "Freshwater intake": "Fresh water drawn from the network to cover what reclaimed water can't supply.",
  "MAE": "Mean absolute error — on average, how far off the AI's forecasts are, in L/min. Lower is better.",
  "R²": "How much of the variation the model explains (0–1). Closer to 1 is better.",
  "Model drift":
    "The AI's forecasts are now much worse than when it was trained — a signal it should be retrained on newer data.",
  "Digital twin":
    "A live mathematical model of the water loop. It derives the flows we can't measure directly and predicts where water quality is heading, so you can act before problems grow.",
};

export const EVENT_LABELS: Record<string, { label: string; detail: string }> = {
  WATER_REUSED: {
    label: "Water reused",
    detail: "Treated wastewater was fed back into the cooling loop instead of fresh water.",
  },
  RO_TREATMENT: {
    label: "RO treatment",
    detail: "Water was sent through reverse-osmosis polishing before reuse.",
  },
  ZLD: {
    label: "ZLD step",
    detail: "Concentrated waste was processed toward zero liquid discharge.",
  },
  DISCHARGE: {
    label: "Discharge",
    detail: "Water left the plant (to the environment or external treatment).",
  },
  BLOWDOWN: {
    label: "Blowdown",
    detail: "The loop drained a little water to flush out concentrated minerals.",
  },
  FRESHWATER_INTAKE: {
    label: "Freshwater intake",
    detail: "Fresh water was drawn from the network.",
  },
  STP_WATER_RECEIVED: {
    label: "STP water received",
    detail: "Treated wastewater arrived from the sewage treatment plant.",
  },
};

export const SCENARIO_LABELS: Record<string, string> = {
  NORMAL: "Normal operation",
  HIGH_TEMPERATURE: "Hot weather",
  HIGH_LOAD: "Peak server load",
  HIGH_TDS: "Dirty reclaimed water",
  LOW_STP_SUPPLY: "Low reclaimed supply",
  WATER_STRESS: "Water crisis",
  UNSAFE_BLOWDOWN: "Unsafe blowdown",
  RECOVERY: "Recovery",
};

export const STATUS_LABELS: Record<string, string> = {
  INSUFFICIENT_DATA: "collecting data",
  UNMONITORED: "not monitored yet",
  DRIFT: "needs retraining",
  OK: "healthy",
  IN_BALANCE: "balanced",
  RISING: "rising",
  FALLING: "falling",
  SHORTFALL: "shortfall",
  SURPLUS: "surplus",
  ADEQUATE: "adequate",
};
