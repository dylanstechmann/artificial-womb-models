/**
 * Barrel export for all pure-float64 ES-module solvers of the artificial-womb-models Live Explorer.
 * Zero external dependencies; verified to < 1e-10 against Python pure-stdlib src/wombmodels/.
 */

export * as mathUtils from "./_math.js";
export * as reactionDiffusion from "./reaction_diffusion.js";
export * as nicheMechanics from "./niche_mechanics.js";
export * as metabolicPartitioning from "./metabolic_partitioning.js";
export * as apOxygenator from "./ap_oxygenator_hydraulics.js";

export {
  METABOLIC_DEMAND_PRESETS,
  DEFAULT_DIFFUSIVITIES,
  gasPhaseToBath,
  directPo2Bath,
  solveDavenportPh,
  solveSteadyState,
  findCriticalRadiiFourThresholds,
  kineticsWithBetaBuf,
} from "./reaction_diffusion.js";

export {
  slsRelaxation,
  prony2Relaxation,
  kwwRelaxation,
  poroelasticTimescaleS,
  poroelasticScalingRatio,
  poroelasticRelaxation,
  boltzmannRampHoldAnalyticProny,
  boltzmannRampHoldNumerical,
  extractAbsoluteHalfTime,
  extractWindowEndHalfTime,
  fitSlsToCurve,
} from "./niche_mechanics.js";

export {
  TCA_PARAM_NAMES,
  METABOLITE_BINS,
  UNIFORM_POSITIONAL_WEIGHTS,
  EXTREME_POSITIONAL_CORNERS,
  tcaRatiosFromAbsoluteFluxes,
  pyruvateMidToPositional,
  solveTcaSteadyState,
  solveTcaFirstTurnAnalytic,
  computeTcaJacobianAndSpectrum,
  decomposeG6pShuffling,
  evalThreeCompartmentTransfer,
} from "./metabolic_partitioning.js";

export {
  BLOOD_PROFILES,
  HEMOLYSIS_LAWS,
  MEMBRANE_PRESETS,
  davenportPhForPco2,
  effectiveP50MmHg,
  hillSo2,
  bloodO2ContentMlDl,
  po2FromO2ContentMmHg,
  bloodCo2ContentMlDl,
  pco2FromCo2ContentMmHg,
  invertCoupledBloodGases,
  computeMembraneMassTransfer,
  ntuEffectiveness,
  solveOxygenatorAxialOde,
  segmentHydraulics,
  oxygenatorHydraulics,
  circuitHydraulicsVaVsVaa,
  termVsPeriviableScalingWall,
  cumulativeHemolysisIndex,
  hemolysisSensitivityEnvelope,
  computeAstmNih,
  evaluateOxygenatorDesign,
} from "./ap_oxygenator_hydraulics.js";
