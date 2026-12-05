import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { KpiCard, ScientificNotice } from "../components/PagePrimitives";

describe("TerraSignal UI Primitives", () => {
  it("renders KPI card with physical units and attribution", () => {
    render(
      <KpiCard
        label="Mean Surface Temp (LST)"
        value={41.2}
        unit="°C"
        sublabel="USGS Landsat C2 L2"
      />
    );
    expect(screen.getByText("Mean Surface Temp (LST)")).toBeInTheDocument();
    expect(screen.getByText("41.2")).toBeInTheDocument();
    expect(screen.getByText("°C")).toBeInTheDocument();
    expect(screen.getByText("USGS Landsat C2 L2")).toBeInTheDocument();
  });

  it("renders scientific warning notice", () => {
    render(
      <ScientificNotice
        title="Correlation vs. Causation"
        variant="warning"
        body="Observational associations are not causal effects."
      />
    );
    expect(screen.getByText("Correlation vs. Causation")).toBeInTheDocument();
    expect(
      screen.getByText("Observational associations are not causal effects.")
    ).toBeInTheDocument();
  });
});
